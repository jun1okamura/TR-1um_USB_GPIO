module top (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       usb_dp_in,
    output reg        usb_dp_out,
    output wire       usb_dp_hiz,
    input  wire       usb_dm_in,
    output reg        usb_dm_out,
    output wire       usb_dm_hiz,
    output reg        led_cfg,
    output wire       usb_pu_en,
    input  wire [3:0] gpio_in,
    output reg  [3:0] gpio_out
);
    assign usb_pu_en = rst_n;

    localparam [2:0] ST_IDLE=0, ST_RX_SYN=1, ST_RX_DAT=2, ST_RX_EOP=3,
                     ST_TX_TRN=4, ST_TX_SYN=5, ST_TX_DAT=6, ST_TX_EOP=7;
    localparam [1:0] CS_IDLE=0, CS_DATAIN=1, CS_STATIN=2, CS_STALL=3;
    localparam [2:0] P_NONE=0, P_SETUP=1, P_IN=2, P_OUT=3, P_DATA0=4, P_DATA1=5, P_ACK=6;
    localparam [2:0] CMD_BAD=0, CMD_DEV=1, CMD_ADDR=2, CMD_CFG=3, CMD_GWR=4, CMD_GRD=5, CMD_CFGD=6;
    localparam [1:0] TX_PID=0, TX_PAY=1, TX_CRC0=2, TX_CRC1=3;

    reg usb_hiz;
    assign usb_dp_hiz = usb_hiz;
    assign usb_dm_hiz = usb_hiz;

    reg dp_s1, dp_s2, dm_s1, dm_s2;
    reg [2:0] phase;
    reg [1:0] se0_cnt;
    reg [2:0] state, ones_cnt, bit_cnt, pkt_pid, req_cmd;
    reg       prev_k, ep0_ok, addr_pend, data_tog, tx_is_data, tx_is_d1;
    reg [3:0] bidx;
    reg [7:0] shreg;
    reg [1:0] exp_type, tx_sub, ctrl_state, tx_blk, req_rt;
    reg [6:0] dev_addr, req_val;
    reg       wlen_big; // 0 => 8B (1st block only), 1 => 18B (3 blocks: 8+8+2)

    wire tx_active = state[2];
    wire line_j    = (~dp_s2) &  dm_s2;
    wire line_k    =  dp_s2  & (~dm_s2);
    wire line_se0  = (~dp_s2) & (~dm_s2);
    wire edge_det  = (dp_s1 ^ dp_s2) | (dm_s1 ^ dm_s2);
    wire rx_en     = (phase == 3'd3);
    wire tx_en     = (phase == 3'd7);
    wire rx_bit    = (dp_s2 == prev_k);
    wire [7:0] rxb = {rx_bit, shreg[7:1]};
    wire bus_reset = (~tx_active) & rx_en & line_se0 & (&se0_cnt);

    // TX PID: if !tx_is_data -> ACK(0010) / STALL(1110) / NAK(1010) encoded in tx_blk
    wire tx_is_ack = (pkt_pid == P_DATA0) || (pkt_pid == P_DATA1);
    wire [3:0] tx_pid_val =
        tx_is_data ? (tx_is_d1 ? 4'b1011 : 4'b0011) :
        tx_is_ack  ? 4'b0010 :
        (ctrl_state == CS_STALL) ? 4'b1110 : 4'b1010;

    // Exact payload length of current IN packet: 0 (ZLP), 1 (GRD), 2 (DEV blk 2), or 8 (DEV blk 0/1)
    wire [3:0] tx_len =
        (ctrl_state == CS_STATIN) ? 4'd0 :
        (req_cmd == CMD_GRD)      ? 4'd1 :
        (tx_blk == 2'd2)          ? 4'd2 : 4'd8;

    wire [2:0] rb = (tx_sub == TX_PAY) ? (bidx[2:0] + 3'd1) : 3'd0;
    reg [7:0] dev_b;
    always @(*) case ({tx_blk, rb})
        5'd0, 5'd9:       dev_b = 8'h12;
        5'd1, 5'd3, 5'd10,
        5'd13, 5'd17:     dev_b = 8'h01;
        5'd2:             dev_b = 8'h10;
        5'd4:             dev_b = 8'hFF;
        5'd7:             dev_b = 8'h08;
        5'd8:             dev_b = 8'h09;
        default:          dev_b = 8'h00;
    endcase
    reg [7:0] cfg_b;
    always @(*) case ({tx_blk, rb})
        5'd0, 5'd9: cfg_b=8'h09; 5'd1: cfg_b=8'h02; 5'd2: cfg_b=8'h12; 5'd4,5'd5: cfg_b=8'h01;
        5'd7: cfg_b=8'h80; 5'd8: cfg_b=8'h19; 5'd10: cfg_b=8'h04; 5'd14: cfg_b=8'hFF; default: cfg_b=8'h00;
    endcase
    wire [7:0] rom_b = (req_cmd==CMD_GRD) ? {4'h0, gpio_in} : (req_cmd==CMD_CFGD) ? cfg_b : dev_b;

    wire p0 = ^gpio_in;
    wire [15:0] crc_g = {~p0, p0, 3'b111, ~gpio_in[3], ~(gpio_in[2]^gpio_in[3]),
                         ~(gpio_in[1]^gpio_in[2]), gpio_in[0]^gpio_in[1], ~gpio_in[0], 5'b0, p0};
    wire [15:0] crc_w =
        (ctrl_state == CS_STATIN) ? 16'h0000 :
        (req_cmd == CMD_GRD)      ? crc_g :
        (req_cmd == CMD_CFGD)     ? ((tx_blk==2'd0)?16'hB00E:(tx_blk==2'd1)?16'hE6A7:16'h4FFE) :
        (tx_blk == 2'd0)          ? 16'h6321 :
        (tx_blk == 2'd1)          ? 16'h8E1D : 16'h8F3F;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            dp_s1<=0; dp_s2<=0; dm_s1<=1; dm_s2<=1; phase<=0; se0_cnt<=0;
            usb_dp_out<=0; usb_dm_out<=1; usb_hiz<=1; led_cfg<=0; gpio_out<=0;
            state<=ST_IDLE; prev_k<=0; ones_cnt<=0; bit_cnt<=0; bidx<=0; shreg<=0;
            pkt_pid<=0; ep0_ok<=0; exp_type<=0; tx_sub<=0; tx_is_data<=0; tx_is_d1<=0;
            dev_addr<=0; addr_pend<=0; data_tog<=0; ctrl_state<=CS_IDLE; tx_blk<=0;
            req_cmd<=0; req_rt<=0; req_val<=0; wlen_big<=0;
        end else begin
            dp_s1<=usb_dp_in; dp_s2<=dp_s1; dm_s1<=usb_dm_in; dm_s2<=dm_s1;
            phase <= (!tx_active && edge_det) ? 3'd0 : (phase + 3'd1);
            se0_cnt <= tx_active ? 2'd0 : (rx_en ? (line_se0 ? (se0_cnt + {1'b0, ~(&se0_cnt)}) : 2'd0) : se0_cnt);

            if (bus_reset) begin
                state<=ST_IDLE; usb_hiz<=1; dev_addr<=0; addr_pend<=0;
                led_cfg<=0; data_tog<=0; ctrl_state<=CS_IDLE; exp_type<=0;
            end else case (state)
                ST_IDLE: begin
                    usb_hiz <= 1'b1;
                    if (rx_en && line_k) begin state<=ST_RX_SYN; prev_k<=1; end
                end
                ST_RX_SYN: if (rx_en) begin
                    if (line_se0) state<=ST_IDLE;
                    else if (line_k && prev_k) begin
                        state<=ST_RX_DAT; prev_k<=1; ones_cnt<=1; bit_cnt<=0; bidx<=0; ep0_ok<=0; pkt_pid<=0;
                    end else if (line_j && !prev_k) state<=ST_IDLE;
                    else prev_k<=line_k;
                end
                ST_RX_DAT: if (rx_en) begin
                    if (line_se0) begin state<=ST_RX_EOP; bit_cnt<=0; end
                    else if (ones_cnt==3'd6) begin prev_k<=dp_s2; ones_cnt<=0; if (rx_bit) state<=ST_IDLE; end
                    else begin
                        prev_k<=dp_s2; ones_cnt<=rx_bit?(ones_cnt+3'd1):3'd0;
                        shreg<=rxb; bit_cnt<=bit_cnt+3'd1;
                        if (bit_cnt==3'd7) begin
                            if (bidx!=4'd15) bidx<=bidx+4'd1;
                            if (bidx==4'd0) begin
                                if (rxb[3:0]==~rxb[7:4]) case (rxb[3:0])
                                    4'b1101: pkt_pid<=P_SETUP; 4'b1001: pkt_pid<=P_IN;
                                    4'b0001: pkt_pid<=P_OUT;   4'b0011: pkt_pid<=P_DATA0;
                                    4'b1011: pkt_pid<=P_DATA1; 4'b0010: pkt_pid<=P_ACK;
                                    default: pkt_pid<=P_NONE;
                                endcase else pkt_pid<=P_NONE;
                            end else if (pkt_pid==P_SETUP || pkt_pid==P_IN || pkt_pid==P_OUT) begin
                                if (bidx==4'd1) ep0_ok <= (rxb[6:0]==dev_addr) && ~rxb[7];
                                else if (bidx==4'd2) ep0_ok <= ep0_ok && (rxb[2:0]==3'd0);
                            end else if (exp_type==2'd1 && pkt_pid==P_DATA0) begin
                                case (bidx)
                                    4'd1: req_rt <= (rxb==8'h00)?2'd1 : (rxb==8'h80)?2'd2 : (rxb[6:5]==2'b10)?2'd3 : 2'd0;
                                    4'd2: req_cmd <=
                                        (req_rt==2'd2 && rxb==8'h06) ? CMD_DEV :
                                        (req_rt==2'd1 && rxb==8'h05) ? CMD_ADDR :
                                        (req_rt==2'd1 && rxb==8'h09) ? CMD_CFG :
                                        (req_rt==2'd3 && rxb==8'h01) ? CMD_GWR :
                                        (req_rt==2'd3 && rxb==8'h03) ? CMD_GRD : CMD_BAD;
                                    4'd3: req_val <= rxb[6:0];
                                    4'd4: if (req_cmd==CMD_DEV) req_cmd <= (rxb==8'h01)?CMD_DEV : (rxb==8'h02)?CMD_CFGD : CMD_BAD;
                                    4'd7: wlen_big <= (rxb > 8'd8);
                                    default: ;
                                endcase
                            end
                        end
                    end
                end
                ST_RX_EOP: if (rx_en && line_j) begin
                    state<=ST_IDLE; bit_cnt<=0;
                    case (pkt_pid)
                        P_SETUP: exp_type <= ep0_ok ? 2'd1 : 2'd0;
                        P_OUT:   exp_type <= ep0_ok ? 2'd2 : 2'd0;
                        P_IN: begin
                            exp_type<=0;
                            if (ep0_ok) begin
                                state<=ST_TX_TRN;
                                tx_is_data <= (ctrl_state==CS_STATIN || ctrl_state==CS_DATAIN);
                                tx_is_d1   <= (ctrl_state==CS_STATIN) ? 1'b1 : data_tog;
                            end
                        end
                        P_DATA0: if (exp_type==2'd1) begin
                            exp_type<=0; data_tog<=1; tx_blk<=0; tx_is_data<=0; state<=ST_TX_TRN;
                            case (req_cmd)
                                CMD_DEV, CMD_CFGD, CMD_GRD: ctrl_state<=CS_DATAIN;
                                CMD_ADDR: begin addr_pend<=1; ctrl_state<=CS_STATIN; end
                                CMD_CFG:  begin led_cfg<=req_val[0]; ctrl_state<=CS_STATIN; end
                                CMD_GWR:  begin gpio_out<=req_val[3:0]; ctrl_state<=CS_STATIN; end
                                default:  ctrl_state<=CS_STALL;
                            endcase
                        end else if (exp_type==2'd2) begin
                            exp_type<=0; ctrl_state<=CS_IDLE; tx_is_data<=0; state<=ST_TX_TRN;
                        end
                        P_DATA1: if (exp_type==2'd2) begin
                            exp_type<=0; ctrl_state<=CS_IDLE; tx_is_data<=0; state<=ST_TX_TRN;
                        end
                        P_ACK: if (ctrl_state==CS_STATIN) begin
                            if (addr_pend) begin dev_addr<=req_val; addr_pend<=0; end
                            ctrl_state<=CS_IDLE;
                        end else if (ctrl_state==CS_DATAIN) begin
                            data_tog<=~data_tog; tx_blk<=tx_blk+2'd1;
                            if (req_cmd==CMD_GRD || !wlen_big || tx_blk==2'd2) ctrl_state<=CS_IDLE;
                        end
                        default: ;
                    endcase
                end
                ST_TX_TRN: begin
                    usb_hiz<=1;
                    if (tx_en) begin
                        if (bit_cnt==3'd2) begin
                            state<=ST_TX_SYN; ones_cnt<=0; tx_sub<=TX_PID; bidx<=0;
                            usb_hiz<=0; usb_dp_out<=1; usb_dm_out<=0; prev_k<=1; bit_cnt<=1;
                        end else bit_cnt<=bit_cnt+3'd1;
                    end
                end
                ST_TX_SYN: if (tx_en) begin
                    if (bit_cnt==3'd7) begin
                        usb_dp_out<=prev_k; usb_dm_out<=~prev_k; ones_cnt<=1; bit_cnt<=0;
                        shreg<={~tx_pid_val, tx_pid_val}; tx_sub<=TX_PID; state<=ST_TX_DAT;
                    end else begin
                        usb_dp_out<=~prev_k; usb_dm_out<=prev_k; prev_k<=~prev_k; bit_cnt<=bit_cnt+3'd1;
                    end
                end
                ST_TX_DAT: if (tx_en) begin
                    if (ones_cnt==3'd6) begin
                        usb_dp_out<=~prev_k; usb_dm_out<=prev_k; prev_k<=~prev_k; ones_cnt<=0;
                    end else begin
                        if (shreg[0]) begin usb_dp_out<=prev_k; usb_dm_out<=~prev_k; ones_cnt<=ones_cnt+3'd1; end
                        else begin usb_dp_out<=~prev_k; usb_dm_out<=prev_k; prev_k<=~prev_k; ones_cnt<=0; end
                        if (bit_cnt!=3'd7) begin shreg<={1'b0, shreg[7:1]}; bit_cnt<=bit_cnt+3'd1; end
                        else begin
                            bit_cnt<=0;
                            case (tx_sub)
                                TX_PID: if (!tx_is_data) state<=ST_TX_EOP;
                                        else if (ctrl_state==CS_STATIN) begin tx_sub<=TX_CRC0; shreg<=0; end
                                        else begin tx_sub<=TX_PAY; bidx<=0; shreg<=rom_b; end
                                TX_PAY: if ((bidx+4'd1)<tx_len) begin bidx<=bidx+4'd1; shreg<=rom_b; end
                                        else begin tx_sub<=TX_CRC0; shreg<=crc_w[7:0]; end
                                TX_CRC0: begin tx_sub<=TX_CRC1; shreg<=crc_w[15:8]; end
                                default: state<=ST_TX_EOP;
                            endcase
                        end
                    end
                end
                ST_TX_EOP: if (tx_en) begin
                    if (ones_cnt==3'd6) begin usb_dp_out<=~prev_k; usb_dm_out<=prev_k; prev_k<=~prev_k; ones_cnt<=0; end
                    else if (bit_cnt<3'd2) begin usb_dp_out<=0; usb_dm_out<=0; bit_cnt<=bit_cnt+3'd1; end
                    else if (bit_cnt==3'd2) begin usb_dp_out<=0; usb_dm_out<=1; bit_cnt<=3; end
                    else begin usb_hiz<=1; state<=ST_IDLE; bit_cnt<=0; end
                end
            endcase
        end
    end
endmodule
