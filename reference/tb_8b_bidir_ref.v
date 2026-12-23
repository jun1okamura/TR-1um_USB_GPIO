`timescale 1ns / 1ps

// =============================================================================
// Self-Checking USB 1.1 Low-Speed Host Testbench for TR-1um USB GPIO
// Compatible with both RTL and post-synthesis Gate-Level (-DGATE_LEVEL) sims.
// =============================================================================

module tb_top;

    // 12 MHz clock (integer 84 ns -> 11.90 MHz, exact 8 clocks per USB LS bit)
    localparam CLK_HALF = 42;
    localparam BIT_CLKS = 8;

    reg        clk;
    reg        rst_n;

    wire       usb_dp_in;
    wire       usb_dp_out;
    wire       usb_dp_hiz;
    wire       usb_dm_in;
    wire       usb_dm_out;
    wire       usb_dm_hiz;

    wire       led_cfg;
    wire       usb_pu_en;

    wire [7:0] gpio_in;
    wire [7:0] gpio_out;
    wire [7:0] gpio_hiz;

    // Host USB driver
    reg        host_oe;
    reg        host_dp;
    reg        host_dm;

    // External GPIO stimulus (only seen on Hi-Z pins)
    reg  [7:0] ext_gpio;

    // Pad bus resolution (models OSS_ESD_5V_DIO + ext 1.5k D- pull-up)
    wire pad_dp = (!usb_dp_hiz) ? usb_dp_out : (host_oe ? host_dp : 1'b0);
    wire pad_dm = (!usb_dm_hiz) ? usb_dm_out : (host_oe ? host_dm : (usb_pu_en ? 1'b1 : 1'b0));
    assign usb_dp_in = pad_dp;
    assign usb_dm_in = pad_dm;

    genvar gi;
    generate
        for (gi = 0; gi < 8; gi = gi + 1) begin : gen_gpio_pad
            assign gpio_in[gi] = (!gpio_hiz[gi]) ? gpio_out[gi] : ext_gpio[gi];
        end
    endgenerate

    top dut (
        .clk        (clk),
        .rst_n      (rst_n),
        .usb_dp_in  (usb_dp_in),
        .usb_dp_out (usb_dp_out),
        .usb_dp_hiz (usb_dp_hiz),
        .usb_dm_in  (usb_dm_in),
        .usb_dm_out (usb_dm_out),
        .usb_dm_hiz (usb_dm_hiz),
        .led_cfg    (led_cfg),
        .usb_pu_en  (usb_pu_en),
        .gpio_in    (gpio_in),
        .gpio_out   (gpio_out),
        .gpio_hiz   (gpio_hiz)
    );

    // Clock generator
    initial clk = 1'b0;
    always #CLK_HALF clk = ~clk;

    // Expected Descriptors
    reg [7:0] exp_dev_desc [0:17];
    reg [7:0] exp_cfg_desc [0:17];

    // RX buffer for host
    reg [7:0] rx_buf [0:31];
    integer   rx_len;
    integer   errors;

    // Host NRZI / bit-stuff TX state
    reg host_k;
    integer host_ones;

    // -------------------------------------------------------------------------
    // Utility Tasks
    // -------------------------------------------------------------------------
    task wait_clks;
        input integer n;
        integer k;
        begin
            for (k = 0; k < n; k = k + 1)
                @(posedge clk);
        end
    endtask

    task check_eq;
        input [31:0] got;
        input [31:0] exp;
        input [255:0] msg;
        begin
            if (got !== exp) begin
                $display("FAIL: %0s -> got 0x%0h, expected 0x%0h (t=%0t)", msg, got, exp, $time);
                errors = errors + 1;
                $fatal(1);
            end
        end
    endtask

    // CRC-5 (USB token: 11 bits [endp, addr], poly x^5 + x^2 + 1)
    function [4:0] calc_crc5;
        input [10:0] data;
        reg [4:0] crc;
        integer i;
        reg fb;
        begin
            crc = 5'h1F;
            for (i = 0; i < 11; i = i + 1) begin
                fb = data[i] ^ crc[0];
                crc = crc >> 1;
                if (fb) crc = crc ^ 5'b10100;
            end
            calc_crc5 = ~crc;
        end
    endfunction

    // CRC-16 update for 1 byte (LSB first, reflected poly 0xA001)
    function [15:0] crc16_byte;
        input [15:0] crc_in;
        input [7:0]  b;
        reg [15:0] crc;
        integer i;
        reg fb;
        begin
            crc = crc_in;
            for (i = 0; i < 8; i = i + 1) begin
                fb = b[i] ^ crc[0];
                crc = crc >> 1;
                if (fb) crc = crc ^ 16'hA001;
            end
            crc16_byte = crc;
        end
    endfunction

    // Send 1 raw NRZI bit with bit-stuffing
    task usb_tx_bit;
        input b;
        begin
            if (b) begin
                host_ones = host_ones + 1;
            end else begin
                host_k    = ~host_k;
                host_ones = 0;
            end
            host_dp = host_k;
            host_dm = ~host_k;
            wait_clks(BIT_CLKS);

            if (host_ones == 6) begin
                host_k    = ~host_k;
                host_ones = 0;
                host_dp   = host_k;
                host_dm   = ~host_k;
                wait_clks(BIT_CLKS);
            end
        end
    endtask

    task usb_tx_byte;
        input [7:0] b;
        integer i;
        begin
            for (i = 0; i < 8; i = i + 1)
                usb_tx_bit(b[i]);
        end
    endtask

    task usb_tx_sync;
        integer i;
        begin
            host_oe   = 1'b1;
            host_k    = 1'b0; // Idle J
            host_ones = 0;
            for (i = 0; i < 7; i = i + 1)
                usb_tx_bit(1'b0);
            usb_tx_bit(1'b1); // End of SYNC: KK
        end
    endtask

    task usb_tx_eop;
        begin
            host_dp = 1'b0;
            host_dm = 1'b0;
            wait_clks(2 * BIT_CLKS);
            host_dp = 1'b0;
            host_dm = 1'b1;
            wait_clks(BIT_CLKS);
            host_oe = 1'b0;
        end
    endtask

    task usb_bus_reset;
        begin
            host_oe = 1'b1;
            host_dp = 1'b0;
            host_dm = 1'b0;
            wait_clks(10 * BIT_CLKS);
            host_dp = 1'b0;
            host_dm = 1'b1;
            wait_clks(4 * BIT_CLKS);
            host_oe = 1'b0;
            wait_clks(4 * BIT_CLKS);
        end
    endtask

    task usb_send_token;
        input [3:0] pid;
        input [6:0] addr;
        input [3:0] endp;
        reg [10:0] tok;
        reg [4:0]  crc;
        begin
            tok = {endp, addr};
            crc = calc_crc5(tok);
            usb_tx_sync;
            usb_tx_byte({~pid, pid});
            usb_tx_byte(tok[7:0]);
            usb_tx_byte({crc, tok[10:8]});
            usb_tx_eop;
        end
    endtask

    task usb_send_handshake;
        input [3:0] pid;
        begin
            usb_tx_sync;
            usb_tx_byte({~pid, pid});
            usb_tx_eop;
        end
    endtask

    task usb_send_data;
        input [3:0] pid;
        input [7:0] d0, d1, d2, d3, d4, d5, d6, d7;
        input integer len;
        reg [15:0] crc;
        reg [7:0]  arr [0:7];
        integer i;
        begin
            arr[0] = d0; arr[1] = d1; arr[2] = d2; arr[3] = d3;
            arr[4] = d4; arr[5] = d5; arr[6] = d6; arr[7] = d7;
            crc = 16'hFFFF;
            usb_tx_sync;
            usb_tx_byte({~pid, pid});
            for (i = 0; i < len; i = i + 1) begin
                usb_tx_byte(arr[i]);
                crc = crc16_byte(crc, arr[i]);
            end
            crc = ~crc;
            usb_tx_byte(crc[7:0]);
            usb_tx_byte(crc[15:8]);
            usb_tx_eop;
        end
    endtask

    // Host receiver: wait for device packet, decode NRZI + unstuff into rx_buf
    task usb_recv_packet;
        output reg ok;
        integer timeout;
        reg prev;
        reg cur;
        reg bit_val;
        integer ones;
        integer bidx;
        reg [7:0] cur_byte;
        integer sync_done;
        integer se0_seen;
        begin
            ok       = 1'b0;
            rx_len   = 0;
            timeout  = 0;
            sync_done = 0;
            se0_seen = 0;

            // Wait for device to drive bus (first K)
            while (timeout < 120 && !(!usb_dp_hiz && pad_dp === 1'b1 && pad_dm === 1'b0)) begin
                @(posedge clk);
                #10;
                timeout = timeout + 1;
            end
            if (timeout >= 120) begin
                ok = 1'b0;
            end else begin
                // Sample mid-bit of SYNC
                wait_clks(BIT_CLKS / 2);
                prev = 1'b1; // K
                // Advance through SYNC until two consecutive K's
                timeout = 0;
                while (!sync_done && timeout < 16) begin
                    wait_clks(BIT_CLKS);
                    #10;
                    cur = pad_dp;
                    if (pad_dp === 1'b0 && pad_dm === 1'b0) begin
                        timeout = 99;
                    end else if (cur && prev) begin
                        sync_done = 1;
                    end
                    prev = cur;
                    timeout = timeout + 1;
                end
                if (!sync_done) begin
                    $display("FAIL: Host failed to detect SYNC from device (t=%0t)", $time);
                    $fatal(1);
                end

                // Receive PID + payload + CRC until SE0
                ones = 1; // Last SYNC bit was 1
                bidx = 0;
                cur_byte = 8'h00;
                while (!se0_seen && rx_len < 32) begin
                    wait_clks(BIT_CLKS);
                    #10;
                    if (pad_dp === 1'b0 && pad_dm === 1'b0) begin
                        se0_seen = 1;
                    end else begin
                        if (pad_dp === 1'b1 && pad_dm === 1'b1) begin
                            $display("FAIL: SE1 detected during device TX (t=%0t)", $time);
                            $fatal(1);
                        end
                        cur = pad_dp;
                        bit_val = (cur == prev);
                        prev = cur;
                        if (ones == 6) begin
                            if (bit_val) begin
                                $display("FAIL: Bit-stuff error from device (t=%0t)", $time);
                                $fatal(1);
                            end
                            ones = 0;
                        end else begin
                            ones = bit_val ? (ones + 1) : 0;
                            cur_byte = {bit_val, cur_byte[7:1]};
                            bidx = bidx + 1;
                            if (bidx == 8) begin
                                rx_buf[rx_len] = cur_byte;
                                rx_len = rx_len + 1;
                                bidx = 0;
                            end
                        end
                    end
                end
                // Wait for EOP completion
                wait_clks(4 * BIT_CLKS);
                if (bidx != 0) begin
                    $display("FAIL: Non-byte-aligned RX from device (rem=%0d bits, t=%0t)", bidx, $time);
                    $fatal(1);
                end
                if (rx_len >= 1) begin
                    if (rx_buf[0][3:0] !== (~rx_buf[0][7:4])) begin
                        $display("FAIL: Bad PID from device: 0x%02h", rx_buf[0]);
                        $fatal(1);
                    end
                end
                ok = 1'b1;
            end
        end
    endtask

    // Verify CRC-16 of received DATA packet (rx_buf[1 .. rx_len-1])
    task verify_rx_crc16;
        reg [15:0] crc;
        integer i;
        begin
            if (rx_len < 3) begin
                $display("FAIL: DATA packet too short (%0d bytes)", rx_len);
                $fatal(1);
            end
            crc = 16'hFFFF;
            for (i = 1; i < rx_len - 2; i = i + 1)
                crc = crc16_byte(crc, rx_buf[i]);
            crc = ~crc;
            check_eq(rx_buf[rx_len - 2], crc[7:0],  "DATA CRC16 L");
            check_eq(rx_buf[rx_len - 1], crc[15:8], "DATA CRC16 H");
        end
    endtask

    // Perform a complete USB Control OUT transfer (no data stage)
    task ctrl_out_nodata;
        input [6:0] addr;
        input [7:0] bmReq, bReq, wValL, wValH, wIdxL, wIdxH;
        reg ok;
        begin
            usb_send_token(4'b1101, addr, 4'd0); // SETUP
            wait_clks(2 * BIT_CLKS);
            usb_send_data(4'b0011, bmReq, bReq, wValL, wValH, wIdxL, wIdxH, 8'h00, 8'h00, 8);
            usb_recv_packet(ok);
            check_eq(ok, 1, "SETUP ACK received");
            check_eq(rx_buf[0], 8'hD2, "SETUP handshake == ACK");

            wait_clks(4 * BIT_CLKS);
            usb_send_token(4'b1001, addr, 4'd0); // IN (Status)
            usb_recv_packet(ok);
            check_eq(ok, 1, "Status IN received");
            check_eq(rx_buf[0], 8'h4B, "Status IN PID == DATA1");
            check_eq(rx_len, 3, "Status IN is ZLP (PID+2B CRC)");
            verify_rx_crc16;
            wait_clks(2 * BIT_CLKS);
            usb_send_handshake(4'b0010); // ACK
            wait_clks(4 * BIT_CLKS);
        end
    endtask

    // Perform a complete USB Control IN transfer and collect data into out_buf
    reg [7:0] ctrl_in_buf [0:31];
    integer   ctrl_in_len;

    task ctrl_in_transfer;
        input [6:0]  addr;
        input [7:0]  bmReq, bReq, wValL, wValH, wLenL, wLenH;
        input integer exp_total;
        reg ok;
        reg exp_tog;
        integer i;
        integer chunk;
        begin
            ctrl_in_len = 0;
            exp_tog = 1'b1; // First IN after SETUP is DATA1

            usb_send_token(4'b1101, addr, 4'd0); // SETUP
            wait_clks(2 * BIT_CLKS);
            usb_send_data(4'b0011, bmReq, bReq, wValL, wValH, 8'h00, 8'h00, wLenL, wLenH, 8);
            usb_recv_packet(ok);
            check_eq(ok, 1, "IN-xfer SETUP ACK");
            check_eq(rx_buf[0], 8'hD2, "IN-xfer SETUP ACK PID");
            wait_clks(4 * BIT_CLKS);

            while (ctrl_in_len < exp_total) begin
                usb_send_token(4'b1001, addr, 4'd0); // IN
                usb_recv_packet(ok);
                check_eq(ok, 1, "DATA IN received");
                if (exp_tog)
                    check_eq(rx_buf[0], 8'h4B, "DATA1 toggle match");
                else
                    check_eq(rx_buf[0], 8'hC3, "DATA0 toggle match");
                verify_rx_crc16;
                chunk = rx_len - 3;
                for (i = 0; i < chunk; i = i + 1) begin
                    ctrl_in_buf[ctrl_in_len + i] = rx_buf[1 + i];
                end
                ctrl_in_len = ctrl_in_len + chunk;
                exp_tog = ~exp_tog;
                wait_clks(2 * BIT_CLKS);
                usb_send_handshake(4'b0010); // ACK
                wait_clks(4 * BIT_CLKS);
            end
            check_eq(ctrl_in_len, exp_total, "Total IN bytes");

            // Status OUT ZLP
            usb_send_token(4'b0001, addr, 4'd0); // OUT
            wait_clks(2 * BIT_CLKS);
            usb_send_data(4'b1011, 8'h00,8'h00,8'h00,8'h00,8'h00,8'h00,8'h00,8'h00, 0);
            usb_recv_packet(ok);
            check_eq(ok, 1, "Status OUT ACK");
            check_eq(rx_buf[0], 8'hD2, "Status OUT ACK PID");
            wait_clks(4 * BIT_CLKS);
        end
    endtask

    // -------------------------------------------------------------------------
    // Main Test Sequence
    // -------------------------------------------------------------------------
    integer idx;
    reg got_pkt;

    initial begin
        // Populate expected descriptors
        exp_dev_desc[0]  = 8'h12; exp_dev_desc[1]  = 8'h01;
        exp_dev_desc[2]  = 8'h10; exp_dev_desc[3]  = 8'h01;
        exp_dev_desc[4]  = 8'hFF; exp_dev_desc[5]  = 8'h00;
        exp_dev_desc[6]  = 8'h00; exp_dev_desc[7]  = 8'h08;
        exp_dev_desc[8]  = 8'h09; exp_dev_desc[9]  = 8'h12;
        exp_dev_desc[10] = 8'h01; exp_dev_desc[11] = 8'h00;
        exp_dev_desc[12] = 8'h00; exp_dev_desc[13] = 8'h01;
        exp_dev_desc[14] = 8'h00; exp_dev_desc[15] = 8'h00;
        exp_dev_desc[16] = 8'h00; exp_dev_desc[17] = 8'h01;

        exp_cfg_desc[0]  = 8'h09; exp_cfg_desc[1]  = 8'h02;
        exp_cfg_desc[2]  = 8'h12; exp_cfg_desc[3]  = 8'h00;
        exp_cfg_desc[4]  = 8'h01; exp_cfg_desc[5]  = 8'h01;
        exp_cfg_desc[6]  = 8'h00; exp_cfg_desc[7]  = 8'h80;
        exp_cfg_desc[8]  = 8'h19; exp_cfg_desc[9]  = 8'h09;
        exp_cfg_desc[10] = 8'h04; exp_cfg_desc[11] = 8'h00;
        exp_cfg_desc[12] = 8'h00; exp_cfg_desc[13] = 8'h00;
        exp_cfg_desc[14] = 8'hFF; exp_cfg_desc[15] = 8'h00;
        exp_cfg_desc[16] = 8'h00; exp_cfg_desc[17] = 8'h00;

        errors   = 0;
        host_oe  = 1'b0;
        host_dp  = 1'b0;
        host_dm  = 1'b1;
        ext_gpio = 8'h00;
        rst_n    = 1'b0;

        // 1. Verify reset state
        wait_clks(4);
        #10;
        check_eq(usb_pu_en,  1'b0,  "Reset usb_pu_en");
        check_eq(led_cfg,    1'b0,  "Reset led_cfg");
        check_eq(usb_dp_hiz, 1'b1,  "Reset usb_dp_hiz");
        check_eq(usb_dm_hiz, 1'b1,  "Reset usb_dm_hiz");
        check_eq(gpio_hiz,   8'hFF, "Reset gpio_hiz (all Hi-Z)");
        check_eq(gpio_out,   8'h00, "Reset gpio_out");

        // 2. Release reset -> D- pull-up asserted
        rst_n = 1'b1;
        wait_clks(4);
        #10;
        check_eq(usb_pu_en, 1'b1, "Post-reset usb_pu_en");

        // 3. USB Bus Reset
        usb_bus_reset;

        // 4. GET_DESCRIPTOR (DEVICE, wLength=8) at addr 0
        ctrl_in_transfer(7'd0, 8'h80, 8'h06, 8'h00, 8'h01, 8'h08, 8'h00, 8);
        for (idx = 0; idx < 8; idx = idx + 1)
            check_eq(ctrl_in_buf[idx], exp_dev_desc[idx], "DEV DESC (8B)");
        $display("[OK] GET_DESCRIPTOR(DEVICE, 8B) at addr 0");

        // 5. SET_ADDRESS(5)
        ctrl_out_nodata(7'd0, 8'h00, 8'h05, 8'h05, 8'h00, 8'h00, 8'h00);
        // Verify addr 0 no longer responds
        usb_send_token(4'b1001, 7'd0, 4'd0);
        usb_recv_packet(got_pkt);
        check_eq(got_pkt, 0, "Addr 0 silent after SET_ADDRESS");
        $display("[OK] SET_ADDRESS(5)");

        // 6. GET_DESCRIPTOR (DEVICE, wLength=18) at addr 5
        ctrl_in_transfer(7'd5, 8'h80, 8'h06, 8'h00, 8'h01, 8'h12, 8'h00, 18);
        for (idx = 0; idx < 18; idx = idx + 1)
            check_eq(ctrl_in_buf[idx], exp_dev_desc[idx], "DEV DESC (18B)");
        $display("[OK] GET_DESCRIPTOR(DEVICE, 18B) at addr 5");

        // 7. GET_DESCRIPTOR (CONFIG, wLength=9) at addr 5
        ctrl_in_transfer(7'd5, 8'h80, 8'h06, 8'h00, 8'h02, 8'h09, 8'h00, 9);
        for (idx = 0; idx < 9; idx = idx + 1)
            check_eq(ctrl_in_buf[idx], exp_cfg_desc[idx], "CFG DESC (9B)");
        $display("[OK] GET_DESCRIPTOR(CONFIG, 9B)");

        // 8. GET_DESCRIPTOR (CONFIG, wLength=255) at addr 5
        ctrl_in_transfer(7'd5, 8'h80, 8'h06, 8'h00, 8'h02, 8'hFF, 8'h00, 18);
        for (idx = 0; idx < 18; idx = idx + 1)
            check_eq(ctrl_in_buf[idx], exp_cfg_desc[idx], "CFG DESC (18B, wLen=255)");
        $display("[OK] GET_DESCRIPTOR(CONFIG, 18B)");

        // 9. GET_STATUS
        ctrl_in_transfer(7'd5, 8'h80, 8'h00, 8'h00, 8'h00, 8'h02, 8'h00, 2);
        check_eq(ctrl_in_buf[0], 8'h00, "GET_STATUS[0]");
        check_eq(ctrl_in_buf[1], 8'h00, "GET_STATUS[1]");
        $display("[OK] GET_STATUS");

        // 10. SET_CONFIGURATION(1)
        ctrl_out_nodata(7'd5, 8'h00, 8'h09, 8'h01, 8'h00, 8'h00, 8'h00);
        #10;
        check_eq(led_cfg, 1'b1, "led_cfg == 1 after SET_CONFIGURATION");

        // 11. GET_CONFIGURATION
        ctrl_in_transfer(7'd5, 8'h80, 8'h08, 8'h00, 8'h00, 8'h01, 8'h00, 1);
        check_eq(ctrl_in_buf[0], 8'h01, "GET_CONFIGURATION == 1");
        $display("[OK] SET_CONFIGURATION / GET_CONFIGURATION");

        // 12. Vendor GPIO_DIR (0x0F: low nibble out, high nibble in)
        ctrl_out_nodata(7'd5, 8'h40, 8'h02, 8'h0F, 8'h00, 8'h00, 8'h00);
        #10;
        check_eq(gpio_hiz, 8'hF0, "GPIO_DIR -> gpio_hiz == 0xF0");

        // 13. Vendor GPIO_WRITE (0x0A)
        ctrl_out_nodata(7'd5, 8'h40, 8'h01, 8'h0A, 8'h00, 8'h00, 8'h00);
        #10;
        check_eq(gpio_out, 8'h0A, "GPIO_WRITE -> gpio_out == 0x0A");
        check_eq(gpio_in[3:0], 4'hA, "GPIO output loopback on low nibble");

        // 14. Vendor GPIO_READ with external stimulus 0xC5 on pads
        ext_gpio = 8'hC5;
        ctrl_in_transfer(7'd5, 8'hC0, 8'h03, 8'h00, 8'h00, 8'h01, 8'h00, 1);
        check_eq(ctrl_in_buf[0], 8'hCA, "GPIO_READ == 0xCA");
        $display("[OK] Vendor GPIO_DIR / GPIO_WRITE / GPIO_READ");

        // 15. Unsupported request -> STALL
        usb_send_token(4'b1101, 7'd5, 4'd0); // SETUP
        wait_clks(2 * BIT_CLKS);
        usb_send_data(4'b0011, 8'h80, 8'h0F, 8'h00, 8'h00, 8'h00, 8'h00, 8'h00, 8'h00, 8);
        usb_recv_packet(got_pkt);
        check_eq(got_pkt, 1, "Unsupported SETUP ACK");
        wait_clks(4 * BIT_CLKS);
        usb_send_token(4'b1001, 7'd5, 4'd0); // IN -> STALL
        usb_recv_packet(got_pkt);
        check_eq(got_pkt, 1, "STALL received");
        check_eq(rx_buf[0], 8'h1E, "STALL PID == 0x1E");
        $display("[OK] Unsupported request -> STALL");

        // 16. USB Bus Reset resets USB state (addr -> 0, led_cfg -> 0)
        usb_bus_reset;
        #10;
        check_eq(led_cfg, 1'b0, "Bus reset clears led_cfg");
        ctrl_in_transfer(7'd0, 8'h80, 8'h08, 8'h00, 8'h00, 8'h01, 8'h00, 1);
        check_eq(ctrl_in_buf[0], 8'h00, "After bus reset, addr 0 responds & cfg == 0");
        $display("[OK] USB Bus Reset recovery");

        // 17. Mid-run async reset
        rst_n = 1'b0;
        wait_clks(4);
        #10;
        check_eq(usb_pu_en, 1'b0,  "Mid-run reset usb_pu_en");
        check_eq(gpio_hiz,  8'hFF, "Mid-run reset gpio_hiz");
        check_eq(gpio_out,  8'h00, "Mid-run reset gpio_out");

        $display("PASS: All TR-1um USB 1.1 Low-Speed GPIO tests passed (0 errors)");
        $finish;
    end

    // Safety timeout watchdog
    initial begin
        #5000000;
        $display("FAIL: Simulation timeout!");
        $fatal(1);
    end

endmodule
