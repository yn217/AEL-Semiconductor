// SVA for the M3 AXI write arbiter fixture (REM-037). NOT YET EXECUTED: no
// SystemVerilog tool was available when written. Observes external handshakes
// plus a small ledger; it does not read DUT internal registers.
module axi_write_arbiter_sva #(parameter int ID_W = 4, parameter int ADDR_W = 32, parameter int DATA_W = 32) (
  input logic clk, rst_n,
  input logic [1:0] s_awvalid, s_awready, s_wvalid, s_wready, s_bvalid, s_bready,
  input logic m_awvalid, m_awready, m_wvalid, m_wready, m_wlast, m_bvalid, m_bready,
  input logic [ID_W-1:0] m_awid,
  input logic [ADDR_W-1:0] m_awaddr,
  input logic [7:0] m_awlen,
  input logic [2:0] m_awsize,
  input logic [1:0] m_awburst,
  input logic [DATA_W-1:0] m_wdata
);
  logic busy, aw_sent, owner, last_contested, last_grant;
  wire [1:0] aw_hs = s_awvalid & s_awready;
  wire [1:0] b_hs = s_bvalid & s_bready;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      busy <= 1'b0; aw_sent <= 1'b0; last_contested <= 1'b0;
    end else begin
      if (aw_hs != 2'b00) begin
        busy <= 1'b1; aw_sent <= 1'b0; owner <= aw_hs[1];
        last_contested <= (s_awvalid == 2'b11); last_grant <= aw_hs[1];
      end
      if (m_awvalid && m_awready) aw_sent <= 1'b1;
      if (b_hs != 2'b00) begin busy <= 1'b0; aw_sent <= 1'b0; end
    end
  end

  // REQ-AWA-001 / VP-AWA-01
  a_aw_onehot0: assert property (@(posedge clk) rst_n |-> $onehot0(s_awready));
  a_aw_idle_only: assert property (@(posedge clk) rst_n && busy |-> s_awready == 2'b00);
  a_aw_rr: assert property (@(posedge clk) rst_n && aw_hs != 2'b00 && s_awvalid == 2'b11 && last_contested
                            |-> aw_hs[1] != last_grant);
  // REQ-AWA-002 / VP-AWA-02
  a_aw_hold: assert property (@(posedge clk) disable iff (!rst_n)
    m_awvalid && !m_awready |=> m_awvalid && $stable({m_awid, m_awaddr, m_awlen, m_awsize, m_awburst}));
  // REQ-AWA-003 / VP-AWA-03,04
  a_w_onehot0: assert property (@(posedge clk) rst_n |-> $onehot0(s_wready));
  a_w_after_aw: assert property (@(posedge clk) rst_n && !(busy && aw_sent) |-> s_wready == 2'b00 && !m_wvalid);
  a_w_owner_only: assert property (@(posedge clk) rst_n && s_wready != 2'b00 |-> s_wready[owner]);
  // VP-AWA-05: WLAST presented but not accepted must be held
  a_w_hold: assert property (@(posedge clk) disable iff (!rst_n)
    m_wvalid && !m_wready |=> m_wvalid && $stable({m_wdata, m_wlast}));
  // REQ-AWA-005 / VP-AWA-06,07
  a_b_owner_only: assert property (@(posedge clk) rst_n && s_bvalid != 2'b00 |-> busy && s_bvalid[owner] && $onehot(s_bvalid));
  // REQ-AWA-007 / VP-AWA-08
  a_reset_quiet: assert property (@(posedge clk) !rst_n |->
    s_awready == 2'b00 && !m_awvalid && s_wready == 2'b00 && !m_wvalid && s_bvalid == 2'b00 && !m_bready);
endmodule

bind axi_write_arbiter axi_write_arbiter_sva #(.ID_W(ID_W), .ADDR_W(ADDR_W), .DATA_W(DATA_W)) u_sva (.*);
