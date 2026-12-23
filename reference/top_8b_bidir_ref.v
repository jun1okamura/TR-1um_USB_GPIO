// =============================================================================
// TR-1um USB 1.1 Low-Speed (1.5 Mbps) Device + 8-bit Bidirectional GPIO
// Module : top (Ultra-compact Digital Core for TR-1um 1.0 um 2-Metal CMOS)
// Target : OpenSUSI TR-1um (3.3 V operation, 12.0 MHz clock, OSS_FRAME_GIO)
// =============================================================================
// Pad polarity for OSS_ESD_5V_DIO:
//   HIZ = 1 -> High-Z (Input mode)
//   HIZ = 0 -> Push-pull output drive (OUT non-inverting)
//
// Low-Speed USB line states:
//   J (Idle) : D+ = 0, D- = 1
//   K        : D+ = 1, D- = 0
//   SE0      : D+ = 0, D- = 0
// =============================================================================

module top (
    input  wire       clk,         // 12.0 MHz (8x oversampling for 1.5 Mbps)
    input  wire       rst_n,       // Async active-low reset

    // USB D+ / D- bidirectional pad interface
    input  wire       usb_dp_in,
    output reg        usb_dp_out,
    output wire       usb_dp_hiz,
    input  wire       usb_dm_in,
    output reg        usb_dm_out,
    output wire       usb_dm_hiz,

    // Status & pull-up control
    output reg        led_cfg,     // High when USB configured (cfg != 0)
    output reg        usb_pu_en,   // External 1.5k D- pull-up enable

    // 8-bit bidirectional GPIO pad interface
    input  wire [7:0] gpio_in,
    output reg  [7:0] gpio_out,
    output wire [7:0] gpio_hiz
);

    // -------------------------------------------------------------------------
    // RX PID Constants (4-bit; wire byte is {~pid, pid} LSB-first)
    // -------------------------------------------------------------------------
    localparam [3:0] PID_OUT   = 4'b0001;
    localparam [3:0] PID_IN    = 4'b1001;
    localparam [3:0] PID_SETUP = 4'b1101;
    localparam [3:0] PID_DATA0 = 4'b0011;
    localparam [3:0] PID_DATA1 = 4'b1011;
    localparam [3:0] PID_ACK   = 4'b0010;

    // Compact 3-bit TX PID code
    localparam [2:0] TXP_ACK   = 3'd0;
    localparam [2:0] TXP_NAK   = 3'd1;
    localparam [2:0] TXP_STALL = 3'd2;
    localparam [2:0] TXP_DATA0 = 3'd3;
    localparam [2:0] TXP_DATA1 = 3'd4;

    // Main SIE State Machine (3 bits)
    localparam [2:0] ST_IDLE   = 3'd0;
    localparam [2:0] ST_RX_SYN = 3'd1;
    localparam [2:0] ST_RX_DAT = 3'd2;
    localparam [2:0] ST_RX_EOP = 3'd3;
    localparam [2:0] ST_TX_TRN = 3'd4;
    localparam [2:0] ST_TX_SYN = 3'd5;
    localparam [2:0] ST_TX_DAT = 3'd6;
    localparam [2:0] ST_TX_EOP = 3'd7;

    // Control Transfer State (2 bits)
    localparam [1:0] CS_IDLE   = 2'd0;
    localparam [1:0] CS_DATAIN = 2'd1;
    localparam [1:0] CS_STATIN = 2'd2;
    localparam [1:0] CS_STALL  = 2'd3;

    // Pre-decoded SETUP Request Command (4 bits, reused as TX response source!)
    localparam [3:0] CMD_BAD      = 4'd0;
    localparam [3:0] CMD_GET_DEV  = 4'd1;
    localparam [3:0] CMD_GET_CFG  = 4'd2;
    localparam [3:0] CMD_GET_STAT = 4'd3;
    localparam [3:0] CMD_GET_CFGV = 4'd4;
    localparam [3:0] CMD_GET_DESC = 4'd5; // Intermediate before wValueH arrives
    localparam [3:0] CMD_SET_ADDR = 4'd6;
    localparam [3:0] CMD_SET_CFG  = 4'd7;
    localparam [3:0] CMD_FEAT     = 4'd8;
    localparam [3:0] CMD_GPIO_WR  = 4'd9;
    localparam [3:0] CMD_GPIO_DIR = 4'd10;
    localparam [3:0] CMD_GPIO_RD  = 4'd11;

    // bmRequestType category (2 bits, temporary during SETUP byte 1->2)
    localparam [1:0] RT_BAD      = 2'd0;
    localparam [1:0] RT_STD_OUT  = 2'd1;
    localparam [1:0] RT_STD_IN   = 2'd2;
    localparam [1:0] RT_VENDOR   = 2'd3; // Combined with req_in = dp/vendor IN/OUT

    // TX Sub-phase (2 bits)
    localparam [1:0] TX_PID    = 2'd0;
    localparam [1:0] TX_PAY    = 2'd1;
    localparam [1:0] TX_CRC0   = 2'd2;
    localparam [1:0] TX_CRC1   = 2'd3;

    // -------------------------------------------------------------------------
    // Registers (minimized for TR-1um 1.0 um 2-Metal routing)
    // -------------------------------------------------------------------------
    reg [7:0] gpio_dir;       // 1=output, 0=input (Hi-Z)
    assign gpio_hiz = ~gpio_dir;

    reg       usb_hiz;
    assign usb_dp_hiz = usb_hiz;
    assign usb_dm_hiz = usb_hiz;

    // Line synchronizer & oversampling phase
    reg       dp_s1, dp_s2;
    reg       dm_s1, dm_s2;
    reg [2:0] phase;
    reg [1:0] se0_cnt;        // Hits 3 on 4th SE0 sample (~2.67 us > 2-bit EOP)

    // SIE state & bit-level engine
    reg [2:0] state;
    reg       prev_k;         // Previous NRZI symbol (1=K, 0=J)
    reg [2:0] ones_cnt;       // Consecutive 1s for bit stuffing/unstuffing
    reg [2:0] bit_cnt;        // Bit index 0..7
    reg [3:0] bidx;           // Shared RX byte_idx & TX payload byte index
    reg [7:0] shreg;          // Shared RX/TX byte shift register

    // Packet / Endpoint tracking
    reg [3:0] pkt_pid;        // Last received PID
    reg       addr_ok;        // Address matched dev_addr
    reg       ep0_ok;         // Address & EP0 matched
    reg [1:0] exp_type;       // 0=none, 1=SETUP DATA0, 2=OUT DATA0/1

    // TX control
    reg [1:0] tx_sub;
    reg [2:0] tx_pid_code;

    // USB device & EP0 control state
    reg [6:0] dev_addr;
    reg       addr_pend;
    reg       data_tog;       // Next EP0 IN DATA PID toggle (0=DATA0, 1=DATA1)
    reg [1:0] ctrl_state;
    reg [1:0] tx_blk;         // 8-byte descriptor block (0, 1, 2)
    reg [4:0] rem_len;        // Remaining bytes (shared with SETUP wLength)

    // Direct-decoded SETUP request & shared 8-bit scratchpad
    // (holds wValueL/pending_addr during SETUP, and latched GPIO/CFGV byte during IN!)
    reg [3:0] req_cmd;
    reg [1:0] req_rt;         // Temporary bmRequestType class (2 bits)
    reg       req_in;         // bmRequestType[7]
    reg [7:0] req_val_l;

    // -------------------------------------------------------------------------
    // Combinational Helpers
    // -------------------------------------------------------------------------
    wire tx_active    = state[2];
    wire line_j       = (~dp_s2) & ( dm_s2);
    wire line_k       = ( dp_s2) & (~dm_s2);
    wire line_se0     = (~dp_s2) & (~dm_s2);
    wire edge_det     = (dp_s1 ^ dp_s2) | (dm_s1 ^ dm_s2);

    wire rx_sample_en = (phase == 3'd3);
    wire tx_tick_en   = (phase == 3'd7);

    wire rx_bit       = (dp_s2 == prev_k);
    wire [7:0] rx_byte_now = {rx_bit, shreg[7:1]};
    wire pid_valid    = (rx_byte_now[3:0] == ~rx_byte_now[7:4]);
    wire bus_reset    = (!tx_active) && rx_sample_en && line_se0 && (se0_cnt == 2'd3);

    reg [3:0] tx_pid_val;
    always @(*) begin
        case (tx_pid_code)
            TXP_ACK:   tx_pid_val = 4'b0010;
            TXP_NAK:   tx_pid_val = 4'b1010;
            TXP_STALL: tx_pid_val = 4'b1110;
            TXP_DATA0: tx_pid_val = 4'b0011;
            default:   tx_pid_val = 4'b1011;
        endcase
    end

    wire       tx_is_data = (tx_pid_code == TXP_DATA0) || (tx_pid_code == TXP_DATA1);
    wire [3:0] tx_len     = (ctrl_state == CS_STATIN) ? 4'd0 :
                            (rem_len > 5'd8) ? 4'd8 : rem_len[3:0];

    // Descriptor / response byte ROM
    wire [3:0] rom_bidx = (tx_sub == TX_PAY) ? (bidx + 4'd1) : 4'd0;
    wire [4:0] cur_idx  = {tx_blk, 3'b000} + {1'b0, rom_bidx};
    reg  [7:0] rom_byte;

    always @(*) begin
        case (req_cmd)
            CMD_GET_DEV: begin
                case (cur_idx)
                    5'd0:    rom_byte = 8'h12;
                    5'd1:    rom_byte = 8'h01;
                    5'd2:    rom_byte = 8'h10;
                    5'd3:    rom_byte = 8'h01;
                    5'd4:    rom_byte = 8'hFF;
                    5'd7:    rom_byte = 8'h08;
                    5'd8:    rom_byte = 8'h09;
                    5'd9:    rom_byte = 8'h12;
                    5'd10:   rom_byte = 8'h01;
                    5'd13:   rom_byte = 8'h01;
                    5'd17:   rom_byte = 8'h01;
                    default: rom_byte = 8'h00;
                endcase
            end
            CMD_GET_CFG: begin
                case (cur_idx)
                    5'd0:    rom_byte = 8'h09;
                    5'd1:    rom_byte = 8'h02;
                    5'd2:    rom_byte = 8'h12;
                    5'd4:    rom_byte = 8'h01;
                    5'd5:    rom_byte = 8'h01;
                    5'd7:    rom_byte = 8'h80;
                    5'd8:    rom_byte = 8'h19;
                    5'd9:    rom_byte = 8'h09;
                    5'd10:   rom_byte = 8'h04;
                    5'd14:   rom_byte = 8'hFF;
                    default: rom_byte = 8'h00;
                endcase
            end
            CMD_GET_CFGV, CMD_GPIO_RD: rom_byte = req_val_l;
            default:                   rom_byte = 8'h00; // CMD_GET_STAT
        endcase
    end

    // Shared 1-byte combinational CRC-16 (poly 0xA001, init 0xFFFF, inverted)
    wire p0 = req_val_l[0] ^ req_val_l[1] ^ req_val_l[2] ^ req_val_l[3] ^
              req_val_l[4] ^ req_val_l[5] ^ req_val_l[6] ^ req_val_l[7];
    wire [15:0] crc_1b = {
        ~p0,
        p0 ^ req_val_l[7],
        ~(req_val_l[6] ^ req_val_l[7]),
        ~(req_val_l[5] ^ req_val_l[6]),
        ~(req_val_l[4] ^ req_val_l[5]),
        ~(req_val_l[3] ^ req_val_l[4]),
        ~(req_val_l[2] ^ req_val_l[3]),
        ~(req_val_l[1] ^ req_val_l[2]),
        req_val_l[0] ^ req_val_l[1],
        ~req_val_l[0],
        5'b00000,
        p0
    };

    // Precomputed ROM CRC-16 for descriptor / status / ZLP packets (0 FFs!)
    reg [15:0] pkt_crc16;
    always @(*) begin
        if (ctrl_state == CS_STATIN || tx_len == 4'd0) begin
            pkt_crc16 = 16'h0000;
        end else begin
            case (req_cmd)
                CMD_GET_DEV: begin
                    case (tx_blk)
                        2'd0:    pkt_crc16 = 16'h6321;
                        2'd1:    pkt_crc16 = 16'h8E1D;
                        default: pkt_crc16 = 16'h8F3F;
                    endcase
                end
                CMD_GET_CFG: begin
                    case (tx_blk)
                        2'd0:    pkt_crc16 = 16'hB00E;
                        2'd1:    pkt_crc16 = (tx_len == 4'd1) ? 16'h7581 : 16'hE6A7;
                        default: pkt_crc16 = 16'h4FFE;
                    endcase
                end
                CMD_GET_STAT: pkt_crc16 = 16'h4FFE;
                default:      pkt_crc16 = crc_1b; // CMD_GET_CFGV / CMD_GPIO_RD
            endcase
        end
    end

    wire tx_raw_bit = shreg[0];

    // -------------------------------------------------------------------------
    // Sequential Logic (single 12 MHz clock, async active-low reset)
    // -------------------------------------------------------------------------
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            dp_s1       <= 1'b0;
            dp_s2       <= 1'b0;
            dm_s1       <= 1'b1;
            dm_s2       <= 1'b1;
            phase       <= 3'd0;
            se0_cnt     <= 2'd0;

            usb_dp_out  <= 1'b0;
            usb_dm_out  <= 1'b1;
            usb_hiz     <= 1'b1;
            usb_pu_en   <= 1'b0;
            led_cfg     <= 1'b0;

            gpio_out    <= 8'h00;
            gpio_dir    <= 8'h00;

            state       <= ST_IDLE;
            prev_k      <= 1'b0;
            ones_cnt    <= 3'd0;
            bit_cnt     <= 3'd0;
            bidx        <= 4'd0;
            shreg       <= 8'h00;

            pkt_pid     <= 4'h0;
            addr_ok     <= 1'b0;
            ep0_ok      <= 1'b0;
            exp_type    <= 2'd0;

            tx_sub      <= TX_PID;
            tx_pid_code <= TXP_NAK;

            dev_addr    <= 7'd0;
            addr_pend   <= 1'b0;
            data_tog    <= 1'b0;
            ctrl_state  <= CS_IDLE;
            tx_blk      <= 2'd0;
            rem_len     <= 5'd0;

            req_cmd     <= CMD_BAD;
            req_rt      <= RT_BAD;
            req_in      <= 1'b0;
            req_val_l   <= 8'h00;
        end else begin
            // Registered pull-up enable (avoids tie-hi cell)
            usb_pu_en <= rst_n;

            // 2-stage line synchronizer
            dp_s1 <= usb_dp_in;
            dp_s2 <= dp_s1;
            dm_s1 <= usb_dm_in;
            dm_s2 <= dm_s1;

            // Oversampling phase recovery
            if (!tx_active && edge_det)
                phase <= 3'd0;
            else
                phase <= phase + 3'd1;

            // SE0 counter for USB Bus Reset
            if (tx_active)
                se0_cnt <= 2'd0;
            else if (rx_sample_en)
                se0_cnt <= line_se0 ? ((se0_cnt != 2'd3) ? se0_cnt + 2'd1 : 2'd3) : 2'd0;

            if (bus_reset) begin
                state      <= ST_IDLE;
                usb_hiz    <= 1'b1;
                dev_addr   <= 7'd0;
                addr_pend  <= 1'b0;
                led_cfg    <= 1'b0;
                data_tog   <= 1'b0;
                ctrl_state <= CS_IDLE;
                exp_type   <= 2'd0;
            end else begin
                case (state)
                    ST_IDLE: begin
                        usb_hiz <= 1'b1;
                        if (rx_sample_en && line_k) begin
                            state  <= ST_RX_SYN;
                            prev_k <= 1'b1;
                        end
                    end

                    ST_RX_SYN: begin
                        if (rx_sample_en) begin
                            if (line_se0) begin
                                state <= ST_IDLE;
                            end else if (line_k && prev_k) begin
                                state    <= ST_RX_DAT;
                                prev_k   <= 1'b1;
                                ones_cnt <= 3'd1;
                                bit_cnt  <= 3'd0;
                                bidx     <= 4'd0;
                                addr_ok  <= 1'b0;
                                ep0_ok   <= 1'b0;
                                pkt_pid  <= 4'h0;
                            end else if (line_j && !prev_k) begin
                                state <= ST_IDLE;
                            end else begin
                                prev_k <= line_k;
                            end
                        end
                    end

                    ST_RX_DAT: begin
                        if (rx_sample_en) begin
                            if (line_se0) begin
                                state   <= ST_RX_EOP;
                                bit_cnt <= 3'd0;
                            end else if (ones_cnt == 3'd6) begin
                                prev_k   <= dp_s2;
                                ones_cnt <= 3'd0;
                                if (rx_bit)
                                    state <= ST_IDLE;
                            end else begin
                                prev_k   <= dp_s2;
                                ones_cnt <= rx_bit ? (ones_cnt + 3'd1) : 3'd0;
                                shreg    <= rx_byte_now;
                                bit_cnt  <= bit_cnt + 3'd1;

                                if (bit_cnt == 3'd7) begin
                                    if (bidx != 4'd15)
                                        bidx <= bidx + 4'd1;

                                    if (bidx == 4'd0) begin
                                        pkt_pid <= pid_valid ? rx_byte_now[3:0] : 4'h0;
                                    end else if (pkt_pid == PID_SETUP ||
                                                 pkt_pid == PID_IN    ||
                                                 pkt_pid == PID_OUT) begin
                                        if (bidx == 4'd1) begin
                                            addr_ok <= (rx_byte_now[6:0] == dev_addr);
                                            ep0_ok  <= ~rx_byte_now[7];
                                        end else if (bidx == 4'd2) begin
                                            ep0_ok <= addr_ok && ep0_ok && (rx_byte_now[2:0] == 3'd0);
                                        end
                                    end else if (exp_type == 2'd1 && pkt_pid == PID_DATA0) begin
                                        case (bidx)
                                            4'd1: begin
                                                req_in <= rx_byte_now[7];
                                                if (rx_byte_now == 8'h00)
                                                    req_rt <= RT_STD_OUT;
                                                else if (rx_byte_now == 8'h80)
                                                    req_rt <= RT_STD_IN;
                                                else if (rx_byte_now[6:5] == 2'b10)
                                                    req_rt <= RT_VENDOR;
                                                else
                                                    req_rt <= RT_BAD;
                                            end
                                            4'd2: begin
                                                if (req_rt == RT_STD_IN) begin
                                                    case (rx_byte_now)
                                                        8'h06:   req_cmd <= CMD_GET_DESC;
                                                        8'h00:   req_cmd <= CMD_GET_STAT;
                                                        8'h08:   req_cmd <= CMD_GET_CFGV;
                                                        default: req_cmd <= CMD_BAD;
                                                    endcase
                                                end else if (req_rt == RT_STD_OUT) begin
                                                    case (rx_byte_now)
                                                        8'h05:   req_cmd <= CMD_SET_ADDR;
                                                        8'h09:   req_cmd <= CMD_SET_CFG;
                                                        8'h01,
                                                        8'h03:   req_cmd <= CMD_FEAT;
                                                        default: req_cmd <= CMD_BAD;
                                                    endcase
                                                end else if (req_rt == RT_VENDOR) begin
                                                    if (!req_in && rx_byte_now == 8'h01)
                                                        req_cmd <= CMD_GPIO_WR;
                                                    else if (!req_in && rx_byte_now == 8'h02)
                                                        req_cmd <= CMD_GPIO_DIR;
                                                    else if (req_in && rx_byte_now == 8'h03)
                                                        req_cmd <= CMD_GPIO_RD;
                                                    else
                                                        req_cmd <= CMD_BAD;
                                                end else begin
                                                    req_cmd <= CMD_BAD;
                                                end
                                            end
                                            4'd3: req_val_l <= rx_byte_now;
                                            4'd4: begin
                                                if (req_cmd == CMD_GET_DESC) begin
                                                    if (rx_byte_now == 8'h01)
                                                        req_cmd <= CMD_GET_DEV;
                                                    else if (rx_byte_now == 8'h02)
                                                        req_cmd <= CMD_GET_CFG;
                                                    else
                                                        req_cmd <= CMD_BAD;
                                                end
                                            end
                                            4'd7: rem_len <= (rx_byte_now > 8'd18) ? 5'd18 : rx_byte_now[4:0];
                                            4'd8: if (rx_byte_now != 8'h00) rem_len <= 5'd18;
                                            default: ;
                                        endcase
                                    end
                                end
                            end
                        end
                    end

                    ST_RX_EOP: begin
                        if (rx_sample_en && line_j) begin
                            state   <= ST_IDLE;
                            bit_cnt <= 3'd0;

                            case (pkt_pid)
                                PID_SETUP: exp_type <= ep0_ok ? 2'd1 : 2'd0;
                                PID_OUT:   exp_type <= ep0_ok ? 2'd2 : 2'd0;

                                PID_IN: begin
                                    exp_type <= 2'd0;
                                    if (ep0_ok) begin
                                        state <= ST_TX_TRN;
                                        if (ctrl_state == CS_STALL)
                                            tx_pid_code <= TXP_STALL;
                                        else if (ctrl_state == CS_STATIN)
                                            tx_pid_code <= TXP_DATA1;
                                        else if (ctrl_state == CS_DATAIN) begin
                                            tx_pid_code <= data_tog ? TXP_DATA1 : TXP_DATA0;
                                            if (req_cmd == CMD_GPIO_RD)
                                                req_val_l <= gpio_in;
                                            else if (req_cmd == CMD_GET_CFGV)
                                                req_val_l <= {7'd0, led_cfg};
                                        end else
                                            tx_pid_code <= TXP_NAK;
                                    end
                                end

                                PID_DATA0: begin
                                    if (exp_type == 2'd1) begin
                                        exp_type    <= 2'd0;
                                        data_tog    <= 1'b1;
                                        tx_blk      <= 2'd0;
                                        tx_pid_code <= TXP_ACK;
                                        state       <= ST_TX_TRN;

                                        case (req_cmd)
                                            CMD_GET_DEV, CMD_GET_CFG:
                                                ctrl_state <= CS_DATAIN;
                                            CMD_GET_STAT: begin
                                                if (rem_len > 5'd2) rem_len <= 5'd2;
                                                ctrl_state <= CS_DATAIN;
                                            end
                                            CMD_GET_CFGV, CMD_GPIO_RD: begin
                                                if (rem_len != 5'd0) rem_len <= 5'd1;
                                                ctrl_state <= CS_DATAIN;
                                            end
                                            CMD_SET_ADDR: begin
                                                addr_pend  <= 1'b1;
                                                ctrl_state <= CS_STATIN;
                                            end
                                            CMD_SET_CFG: begin
                                                led_cfg    <= (req_val_l != 8'h00);
                                                ctrl_state <= CS_STATIN;
                                            end
                                            CMD_FEAT:
                                                ctrl_state <= CS_STATIN;
                                            CMD_GPIO_WR: begin
                                                gpio_out   <= req_val_l;
                                                ctrl_state <= CS_STATIN;
                                            end
                                            CMD_GPIO_DIR: begin
                                                gpio_dir   <= req_val_l;
                                                ctrl_state <= CS_STATIN;
                                            end
                                            default:
                                                ctrl_state <= CS_STALL;
                                        endcase
                                    end else if (exp_type == 2'd2) begin
                                        exp_type    <= 2'd0;
                                        ctrl_state  <= CS_IDLE;
                                        tx_pid_code <= TXP_ACK;
                                        state       <= ST_TX_TRN;
                                    end
                                end

                                PID_DATA1: begin
                                    if (exp_type == 2'd2) begin
                                        exp_type    <= 2'd0;
                                        ctrl_state  <= CS_IDLE;
                                        tx_pid_code <= TXP_ACK;
                                        state       <= ST_TX_TRN;
                                    end
                                end

                                PID_ACK: begin
                                    if (ctrl_state == CS_STATIN) begin
                                        if (addr_pend) begin
                                            dev_addr  <= req_val_l[6:0];
                                            addr_pend <= 1'b0;
                                        end
                                        ctrl_state <= CS_IDLE;
                                    end else if (ctrl_state == CS_DATAIN) begin
                                        data_tog <= ~data_tog;
                                        tx_blk   <= tx_blk + 2'd1;
                                        if (rem_len <= 5'd8) begin
                                            rem_len    <= 5'd0;
                                            ctrl_state <= CS_IDLE;
                                        end else begin
                                            rem_len <= rem_len - 5'd8;
                                        end
                                    end
                                end

                                default: ;
                            endcase
                        end
                    end

                    ST_TX_TRN: begin
                        usb_hiz <= 1'b1;
                        if (tx_tick_en) begin
                            if (bit_cnt == 3'd2) begin
                                state      <= ST_TX_SYN;
                                ones_cnt   <= 3'd0;
                                tx_sub     <= TX_PID;
                                bidx       <= 4'd0;
                                usb_hiz    <= 1'b0;
                                usb_dp_out <= 1'b1;
                                usb_dm_out <= 1'b0;
                                prev_k     <= 1'b1;
                                bit_cnt    <= 3'd1;
                            end else begin
                                bit_cnt <= bit_cnt + 3'd1;
                            end
                        end
                    end

                    ST_TX_SYN: begin
                        if (tx_tick_en) begin
                            if (bit_cnt == 3'd7) begin
                                usb_dp_out <= prev_k;
                                usb_dm_out <= ~prev_k;
                                ones_cnt   <= 3'd1;
                                bit_cnt    <= 3'd0;
                                shreg      <= {~tx_pid_val, tx_pid_val};
                                tx_sub     <= TX_PID;
                                state      <= ST_TX_DAT;
                            end else begin
                                usb_dp_out <= ~prev_k;
                                usb_dm_out <= prev_k;
                                prev_k     <= ~prev_k;
                                bit_cnt    <= bit_cnt + 3'd1;
                            end
                        end
                    end

                    ST_TX_DAT: begin
                        if (tx_tick_en) begin
                            if (ones_cnt == 3'd6) begin
                                usb_dp_out <= ~prev_k;
                                usb_dm_out <= prev_k;
                                prev_k     <= ~prev_k;
                                ones_cnt   <= 3'd0;
                            end else begin
                                if (tx_raw_bit) begin
                                    usb_dp_out <= prev_k;
                                    usb_dm_out <= ~prev_k;
                                    ones_cnt   <= ones_cnt + 3'd1;
                                end else begin
                                    usb_dp_out <= ~prev_k;
                                    usb_dm_out <= prev_k;
                                    prev_k     <= ~prev_k;
                                    ones_cnt   <= 3'd0;
                                end

                                if (bit_cnt != 3'd7) begin
                                    shreg   <= {1'b0, shreg[7:1]};
                                    bit_cnt <= bit_cnt + 3'd1;
                                end else begin
                                    bit_cnt <= 3'd0;
                                    case (tx_sub)
                                        TX_PID: begin
                                            if (!tx_is_data)
                                                state <= ST_TX_EOP;
                                            else if (tx_len == 4'd0) begin
                                                tx_sub <= TX_CRC0;
                                                shreg  <= pkt_crc16[7:0];
                                            end else begin
                                                tx_sub <= TX_PAY;
                                                bidx   <= 4'd0;
                                                shreg  <= rom_byte;
                                            end
                                        end
                                        TX_PAY: begin
                                            if (bidx + 4'd1 >= tx_len) begin
                                                tx_sub <= TX_CRC0;
                                                shreg  <= pkt_crc16[7:0];
                                            end else begin
                                                bidx  <= bidx + 4'd1;
                                                shreg <= rom_byte;
                                            end
                                        end
                                        TX_CRC0: begin
                                            tx_sub <= TX_CRC1;
                                            shreg  <= pkt_crc16[15:8];
                                        end
                                        TX_CRC1: state <= ST_TX_EOP;
                                    endcase
                                end
                            end
                        end
                    end

                    ST_TX_EOP: begin
                        if (tx_tick_en) begin
                            if (ones_cnt == 3'd6) begin
                                usb_hiz    <= 1'b0;
                                usb_dp_out <= ~prev_k;
                                usb_dm_out <= prev_k;
                                prev_k     <= ~prev_k;
                                ones_cnt   <= 3'd0;
                            end else if (bit_cnt == 3'd0 || bit_cnt == 3'd1) begin
                                usb_hiz    <= 1'b0;
                                usb_dp_out <= 1'b0;
                                usb_dm_out <= 1'b0;
                                bit_cnt    <= bit_cnt + 3'd1;
                            end else if (bit_cnt == 3'd2) begin
                                usb_hiz    <= 1'b0;
                                usb_dp_out <= 1'b0;
                                usb_dm_out <= 1'b1;
                                bit_cnt    <= bit_cnt + 3'd1;
                            end else begin
                                usb_hiz    <= 1'b1;
                                usb_dp_out <= 1'b0;
                                usb_dm_out <= 1'b1;
                                bit_cnt    <= 3'd0;
                                state      <= ST_IDLE;
                            end
                        end
                    end

                    default: state <= ST_IDLE;
                endcase
            end
        end
    end

endmodule
