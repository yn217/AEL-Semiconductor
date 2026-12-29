`timescale 1ns/100ps
module axi_write_arbiter_directed_tb;
  logic clk = 0, rst_n = 0;
  always #5 clk = ~clk;
  logic [1:0] s_awvalid = 0, s_awready, s_wvalid = 0, s_wready;
  logic [1:0] s_wlast = 0, s_bvalid, s_bready = 0;
  logic [1:0][3:0] s_awid = '0, s_wstrb = '1;
  logic [1:0][31:0] s_awaddr = '0, s_wdata = '0;
  logic [1:0][7:0] s_awlen = '0;
  logic [1:0][2:0] s_awsize = '0;
  logic [1:0][1:0] s_awburst = '0;
  logic [3:0] s_bid, m_awid, m_bid = 0;
  logic [1:0] s_bresp, m_bresp = 0, m_awburst;
  logic m_awvalid, m_awready = 0, m_wvalid, m_wready = 0, m_wlast;
  logic m_bvalid = 0, m_bready;
  logic [31:0] m_awaddr, m_wdata;
  logic [7:0] m_awlen;
  logic [2:0] m_awsize;
  logic [3:0] m_wstrb;
  axi_write_arbiter dut (.*);

  task automatic reset_check();
    rst_n = 0;
    #1;
    if ((|s_awready) || (|s_wready) || (|s_bvalid) || m_awvalid || m_wvalid || m_bready)
      $fatal(1, "handshake during reset");
    @(negedge clk);
    s_awvalid = 0; s_wvalid = 0; m_bvalid = 0;
    rst_n = 1;
  endtask

  // Enter each phase through external handshakes before resetting it.
  // Requester 1 owns the transaction, so the next grant checks pointer reset.
  task automatic reset_in_phase(input int phase);
    s_awlen[1] = 0;
    s_awvalid = 2'b10;
    s_wvalid = 2'b10;
    s_wlast = 2'b10;
    s_bready = 0;
    m_awready = 1;
    m_wready = 1;
    #1;
    if (s_awready != 2'b10) $fatal(1, "setup AW grant");
    @(negedge clk);
    s_awvalid = 0;
    #1;
    if (!m_awvalid || (|s_wready)) $fatal(1, "setup AW_PENDING");
    if (phase >= 1) begin
      @(negedge clk);
      #1;
      if (!m_wvalid || s_wready != 2'b10) $fatal(1, "setup WRITE");
    end
    if (phase >= 2) begin
      @(negedge clk);
      m_bvalid = 1;
      #1;
      if (s_bvalid != 2'b10 || m_bready) $fatal(1, "setup RESP");
    end
    reset_check();
    s_awvalid = 2'b11;
    #1;
    if (s_awready != 2'b01 || m_awvalid || m_wvalid || (|s_bvalid))
      $fatal(1, "reset did not clear transaction and pointer");
    reset_check();
  endtask

  initial begin
    @(negedge clk);
    reset_check();
    s_awvalid = 2'b11; s_awid[0] = 3; s_awid[1] = 7;
    s_awaddr[0] = 'h1000; s_awaddr[1] = 'h2000;
    s_awlen[0] = 1; s_awlen[1] = 0;
    s_wvalid = 2'b11; s_wdata[0] = 'hA; s_wdata[1] = 'hB;
    s_wlast = 2'b10;
    #1;
    if (s_awready != 2'b01 || (|s_wready) || m_wvalid) $fatal(1, "initial grant/early W");
    @(negedge clk);
    s_awvalid = 2'b10;
    #1;
    if (!m_awvalid || m_awid != 3 || m_awaddr != 'h1000 || (|s_awready) || (|s_wready))
      $fatal(1, "AW hold");
    @(negedge clk);
    m_awready = 1;
    @(negedge clk);
    m_wready = 1;
    #1;
    if (!m_wvalid || m_wdata != 'hA || m_wlast || s_wready != 2'b01)
      $fatal(1, "first W owner");
    @(negedge clk);
    s_wdata[0] = 'hC; s_wlast[0] = 1; m_wready = 0;
    @(negedge clk);
    #1;
    if (!m_wvalid || !m_wlast || m_wdata != 'hC || (|s_awready) || (|s_wready))
      $fatal(1, "WLAST presented while stalled");
    @(negedge clk);
    m_wready = 1;
    @(negedge clk);
    s_wvalid[0] = 0; m_bvalid = 1; m_bid = 3; s_bready = 2'b10;
    #1;
    if (s_bvalid != 2'b01 || m_bready || (|s_awready)) $fatal(1, "B stall ownership");
    @(negedge clk);
    s_bready = 2'b01;
    @(negedge clk);
    m_bvalid = 0;
    #1;
    if (s_awready != 2'b10) $fatal(1, "second requester grant");
    @(negedge clk);
    s_awvalid = 0;
    #1;
    if (!m_awvalid || m_awid != 7) $fatal(1, "second AW");
    @(negedge clk);
    #1;
    if (!m_wvalid || m_wdata != 'hB || !m_wlast || s_wready != 2'b10)
      $fatal(1, "second W owner");
    @(negedge clk);
    s_wvalid[1] = 0; m_bvalid = 1; m_bid = 7; s_bready = 2'b10;
    #1;
    if (s_bvalid != 2'b10 || !m_bready || s_bid != 7) $fatal(1, "second B owner");
    @(negedge clk);
    m_bvalid = 0;
    // Reset in AW_PENDING, WRITE and RESP independently.
    reset_check();
    for (int phase = 0; phase < 3; phase++) reset_in_phase(phase);
    #1;
    if (|s_awready) $fatal(1, "unexpected grant after reset");
    $display("PASS directed AXI stalls and resets");
    $finish;
  end
  initial begin
    #2000;
    $fatal(1, "timeout");
  end
endmodule
