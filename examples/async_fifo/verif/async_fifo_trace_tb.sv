// Port-trace bench for the independent async FIFO oracle (L29, REM-036).
// This bench only drives stimulus and prints port values; it holds no expected
// values. tests/async_fifo_oracle.py judges the trace from the ports alone.
//
// Each line is sampled at a clock edge before the edge's register updates
// (the "pre" values the spec uses for acceptance):
//   W <tick> <w_ready> <wr_en> <wr_data hex> <full> <wr_accept>
//   R <tick> <r_ready> <rd_en> <empty> <rd_accept> <rd_valid> <rd_data hex>
//   A <tick> <arst_n>
// <tick> is in 100 ps units. Scenario and clocks come from plusargs:
//   +SCN=fw|fr|ratio|rstop|wstop|reset|same  +SEED=<n>
`timescale 1ns/100ps
module async_fifo_trace_tb;
  localparam int WIDTH = 32;
  localparam int DEPTH = 8;

  logic wclk = 0, rclk = 0, arst_n = 0;
  logic wr_en = 0, rd_en = 0;
  logic [WIDTH-1:0] wr_data = '0;
  logic full, wr_accept, w_ready, empty, rd_accept, rd_valid, r_ready;
  logic [WIDTH-1:0] rd_data;

  async_fifo #(.WIDTH(WIDTH), .DEPTH(DEPTH)) dut (.*);

  string scn = "fw";
  int seed = 1;
  real whalf = 5.0, rhalf = 11.5, rphase = 3.0;
  bit wrun = 1, rrun = 1;
  int write_pct = 0, read_pct = 0;
  logic [WIDTH-1:0] next_value = 32'hA000_0000;

  function automatic longint tick();
    return longint'($realtime * 10.0 + 0.5);
  endfunction

  initial begin
    void'($value$plusargs("SCN=%s", scn));
    void'($value$plusargs("SEED=%d", seed));
    void'($urandom(seed));
    case (scn)
      "fr":    begin whalf = 11.5; rhalf = 5.0; rphase = 3.0; end
      "ratio": begin whalf = 6.5;  rhalf = 4.5; rphase = 1.0; end
      "same":  begin whalf = 5.0;  rhalf = 5.0; rphase = 0.0; end
      default: begin whalf = 5.0;  rhalf = 11.5; rphase = 3.0; end
    endcase
  end

  initial begin
    #0.1;
    forever begin
      #(whalf);
      if (wrun) wclk = ~wclk;
    end
  end
  initial begin
    #0.1;
    #(rphase);
    forever begin
      #(rhalf);
      if (rrun) rclk = ~rclk;
    end
  end

  always @(arst_n) $display("A %0d %0d", tick(), arst_n);

  always @(posedge wclk)
    $display("W %0d %0d %0d %h %0d %0d", tick(), w_ready, wr_en, wr_data, full, wr_accept);
  always @(posedge rclk)
    $display("R %0d %0d %0d %0d %0d %0d %h", tick(), r_ready, rd_en, empty, rd_accept, rd_valid, rd_data);

  // Drive requests away from the sampling edge.
  always @(negedge wclk) begin
    // Every presented word is unique, so order errors cannot hide.
    wr_en <= ($urandom_range(99) < write_pct);
    wr_data <= next_value;
    next_value <= next_value + 1;
  end
  always @(negedge rclk) rd_en <= ($urandom_range(99) < read_pct);

  task automatic both_ready();
    wait (w_ready && r_ready);
    repeat (2) @(posedge wclk);
    repeat (2) @(posedge rclk);
  endtask

  task automatic common_reset(real hold, bit keep_requests);
    if (!keep_requests) begin write_pct = 0; read_pct = 0; end
    @(negedge wclk);
    #1.3 arst_n = 0;
    #(hold) arst_n = 1;
    both_ready();
  endtask

  initial begin
    #23 arst_n = 1;
    both_ready();
    case (scn)
      "fw": begin  // VP-AF-01: write fast, read slow
        write_pct = 100; read_pct = 30;
        repeat (300) @(posedge wclk);
      end
      "fr": begin  // VP-AF-02: read fast, write slow
        write_pct = 30; read_pct = 100;
        repeat (300) @(posedge rclk);
      end
      "ratio": begin  // VP-AF-03: non-integer ratio and pointer wrap
        write_pct = 65; read_pct = 65;
        repeat (500) @(posedge wclk);
      end
      "rstop": begin  // VP-AF-04: read clock stopped, fill, resume
        write_pct = 60; read_pct = 60;
        repeat (60) @(posedge wclk);
        @(negedge rclk) rrun = 0;
        write_pct = 100;
        repeat (40) @(posedge wclk);
        rrun = 1;
        read_pct = 100;
        repeat (80) @(posedge wclk);
      end
      "wstop": begin  // VP-AF-05: write clock stopped, drain, resume
        write_pct = 60; read_pct = 60;
        repeat (60) @(posedge rclk);
        @(negedge wclk) wrun = 0;
        read_pct = 100;
        repeat (40) @(posedge rclk);
        wrun = 1;
        write_pct = 100;
        repeat (80) @(posedge rclk);
      end
      "reset": begin  // VP-AF-06: reset with data inside, requests held across it
        write_pct = 100; read_pct = 20;
        repeat (40) @(posedge wclk);
        common_reset(17.0, 1);
        write_pct = 50; read_pct = 50;
        repeat (120) @(posedge wclk);
        common_reset(31.0, 0);
        write_pct = 70; read_pct = 70;
        repeat (120) @(posedge wclk);
      end
      "same": begin  // coincident edges of both domains
        write_pct = 70; read_pct = 70;
        repeat (300) @(posedge wclk);
      end
      default: $fatal(1, "unknown scenario");
    endcase
    write_pct = 0; read_pct = 100;
    repeat (60) @(posedge rclk);
    $display("END %0d", tick());
    $finish;
  end
endmodule
