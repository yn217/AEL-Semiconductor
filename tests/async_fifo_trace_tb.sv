// Trace-dump bench for the independent oracle (tests/reference/async_fifo_oracle.py).
// It only samples ports just before each clock edge and prints one EV line per
// edge; it contains no expected values. Times are printed in 0.5 ns ticks.
`timescale 1ns/100ps
module async_fifo_trace_tb;
  localparam int WIDTH = 32;
  logic wclk = 0, rclk = 0, arst_n;
  logic wr_en = 0, rd_en = 0;
  logic [WIDTH-1:0] wr_data = '0;
  wire full, wr_accept, w_ready, empty, rd_accept, rd_valid, r_ready;
  wire [WIDTH-1:0] rd_data;

  async_fifo #(.WIDTH(WIDTH), .DEPTH(8)) dut (.*);

  real wp = 5.0, rp = 13.0, woff = 1.0, roff = 2.0, horizon = 900.0;
  integer wmode = 0, rmode = 0, rst2 = 0;
  integer wk = 0, rk = 0, probe_en = 0;
  logic env_go = 0, draining = 0;

  function automatic integer tick(input real t);
    return $rtoi(t * 2.0 + 0.001);
  endfunction

  function automatic logic enable(input integer mode, input integer k, input bit is_read);
    case (mode)
      0: return 1'b1;
      1: return is_read ? (k % 4 != 1) : (k % 3 != 0);
      2: return !(k >= 5 && k < 60);
      3: return (k % 5 == 0) || ($realtime > 200.0);
      default: return 1'b0;
    endcase
  endfunction

  initial begin
    void'($value$plusargs("WP=%f", wp));
    void'($value$plusargs("RP=%f", rp));
    void'($value$plusargs("WOFF=%f", woff));
    void'($value$plusargs("ROFF=%f", roff));
    void'($value$plusargs("HORIZON=%f", horizon));
    void'($value$plusargs("WMODE=%d", wmode));
    void'($value$plusargs("RMODE=%d", rmode));
    void'($value$plusargs("RST2=%d", rst2));
    void'($value$plusargs("PROBE=%d", probe_en));
    fork
      begin
        #(woff);
        forever begin wclk = 1; #0.5; wclk = 0; #(wp - 0.5); end
      end
      begin
        #(roff);
        forever begin rclk = 1; #0.5; rclk = 0; #(rp - 0.5); end
      end
      begin : p_reset
        real rel;
        rel = (rst2 != 0) ? 20.5 : 10.5;
        arst_n = 0;
        $display("EV x t=%0d level=0", tick($realtime));
        #(rel);
        arst_n = 1;
        $display("EV x t=%0d level=1", tick($realtime));
        if (rst2 != 0) begin
          #(160.5 - rel);
          arst_n = 0; wr_en = 0; rd_en = 0; env_go = 0;
          $display("EV x t=%0d level=0", tick($realtime));
          #40.0;
          arst_n = 1;
          $display("EV x t=%0d level=1", tick($realtime));
        end
      end
      begin
        #(horizon);
        draining = 1;
        #(2.0 * rp + 2.0 * wp);
        $display("DONE");
        $finish;
      end
    join
  end

  always @(posedge wclk) begin
    $display("EV w t=%0d en=%0d data=%0d ready=%0d peerReady=%0d full=%0d accept=%0d gray=%0d probe=%0d",
             tick($realtime), wr_en, wr_data, w_ready, r_ready, full, wr_accept, dut.wgray,
             probe_en != 0 && !env_go);
    if (w_ready && r_ready) env_go <= 1'b1;
    wr_en <= arst_n && !draining && (env_go || probe_en != 0) && enable(wmode, wk, 1'b0);
    wr_data <= WIDTH'(tick($realtime) * 7 + wk + 1);
    wk <= wk + 1;
  end

  always @(posedge rclk) begin
    $display("EV r t=%0d en=%0d ready=%0d peerReady=%0d empty=%0d accept=%0d valid=%0d rdata=%0d gray=%0d",
             tick($realtime), rd_en, r_ready, w_ready, empty, rd_accept, rd_valid, rd_data, dut.rgray);
    rd_en <= arst_n && !draining && env_go && enable(rmode, rk, 1'b1);
    rk <= rk + 1;
  end
endmodule
