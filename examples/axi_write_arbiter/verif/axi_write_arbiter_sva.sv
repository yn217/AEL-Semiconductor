// SVA for the AXI write arbiter (REM-037), written from specs/axi_write_arbiter.md.
// Executed with Verilator --assert by tests/test_ip_sva_rtl.py.
// Run with Verilator 5.020 and 5.052 by tests/test_axi_write_arbiter_rtl_oracle.py (#205).
// Observes external ports plus a small independent ledger; no DUT internal registers.
module axi_write_arbiter_sva #(parameter int ID_W = 4, parameter int ADDR_W = 32, parameter int DATA_W = 32) (
  input logic clk, rst_n,
  input logic [1:0] s_awvalid, s_awready, s_wvalid, s_wready, s_bvalid, s_bready,
  input logic [1:0][ID_W-1:0] s_awid,
  input logic [1:0][ADDR_W-1:0] s_awaddr,
  input logic [1:0][7:0] s_awlen,
  input logic [1:0][2:0] s_awsize,
  input logic [1:0][1:0] s_awburst,
  input logic [1:0][DATA_W-1:0] s_wdata,
  input logic [1:0][DATA_W/8-1:0] s_wstrb,
  input logic [1:0] s_wlast,
  input logic m_awvalid, m_awready, m_wvalid, m_wready, m_wlast, m_bvalid, m_bready,
  input logic [ID_W-1:0] m_awid,
  input logic [ADDR_W-1:0] m_awaddr,
  input logic [7:0] m_awlen,
  input logic [2:0] m_awsize,
  input logic [1:0] m_awburst,
  input logic [DATA_W-1:0] m_wdata,
  input logic [DATA_W/8-1:0] m_wstrb,
  input logic [ID_W-1:0] s_bid, m_bid,
  input logic [1:0] s_bresp, m_bresp
);
  logic busy, aw_sent, owner, last_contested, last_grant, l_ptr;
  logic [ID_W-1:0] l_id;
  logic [ADDR_W-1:0] l_addr;
  logic [7:0] l_len;
  logic [2:0] l_size;
  logic [1:0] l_burst;
  logic [8:0] l_beats;  // LEN=255 represents 256 beats
  wire [1:0] aw_hs = s_awvalid & s_awready;
  wire [1:0] b_hs = s_bvalid & s_bready;
  wire m_b_hs = m_bvalid && m_bready;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      busy <= 1'b0; aw_sent <= 1'b0; last_contested <= 1'b0; owner <= 1'b0; l_beats <= 9'd0; l_ptr <= 1'b0;
    end else begin
      if (aw_hs != 2'b00) begin
        busy <= 1'b1; aw_sent <= 1'b0; owner <= aw_hs[1];
        last_contested <= (s_awvalid == 2'b11); last_grant <= aw_hs[1];
        l_id <= aw_hs[1] ? s_awid[1] : s_awid[0];
        l_addr <= aw_hs[1] ? s_awaddr[1] : s_awaddr[0];
        l_len <= aw_hs[1] ? s_awlen[1] : s_awlen[0];
        l_size <= aw_hs[1] ? s_awsize[1] : s_awsize[0];
        l_burst <= aw_hs[1] ? s_awburst[1] : s_awburst[0];
        l_beats <= 9'd0;
      end
      if (m_awvalid && m_awready) aw_sent <= 1'b1;
      if (m_wvalid && m_wready) l_beats <= l_beats + 9'd1;
      if (b_hs != 2'b00 || m_b_hs) begin busy <= 1'b0; aw_sent <= 1'b0; end
      if (m_b_hs) l_ptr <= ~owner;
    end
  end

  // REQ-AWA-001 / VP-AWA-01
  a_aw_onehot0: assert property (@(posedge clk) rst_n |-> $onehot0(s_awready));
  a_aw_idle_only: assert property (@(posedge clk) rst_n && busy |-> s_awready == 2'b00);
  a_aw_rr: assert property (@(posedge clk) rst_n && aw_hs != 2'b00 && s_awvalid == 2'b11 && last_contested
                            |-> aw_hs[1] != last_grant);
  a_rr: assert property (@(posedge clk) disable iff (!rst_n)
    !busy && s_awvalid == 2'b11 |-> s_awready == (l_ptr ? 2'b10 : 2'b01));
  // REQ-AWA-002 / VP-AWA-02
  a_aw_hold: assert property (@(posedge clk) disable iff (!rst_n)
    m_awvalid && !m_awready |=> m_awvalid && $stable({m_awid, m_awaddr, m_awlen, m_awsize, m_awburst}));
  a_aw_payload: assert property (@(posedge clk) disable iff (!rst_n)
    m_awvalid |-> m_awid == l_id && m_awaddr == l_addr && m_awlen == l_len
                  && m_awsize == l_size && m_awburst == l_burst);
  // REQ-AWA-003 / VP-AWA-03,04
  a_w_onehot0: assert property (@(posedge clk) rst_n |-> $onehot0(s_wready));
  a_w_after_aw: assert property (@(posedge clk) rst_n && !(busy && aw_sent) |-> s_wready == 2'b00 && !m_wvalid);
  a_w_owner_only: assert property (@(posedge clk) rst_n && s_wready != 2'b00 |-> s_wready[owner]);
  a_w_owner_exact: assert property (@(posedge clk) disable iff (!rst_n)
    s_wready != 2'b00 |-> s_wready == (owner ? 2'b10 : 2'b01));
  a_w_after_aw_sent: assert property (@(posedge clk) disable iff (!rst_n) s_wready != 2'b00 |-> aw_sent);
  // VP-AWA-05: WLAST presented but not accepted must be held
  a_w_hold: assert property (@(posedge clk) disable iff (!rst_n)
    m_wvalid && !m_wready |=> m_wvalid && $stable({m_wdata, m_wstrb, m_wlast}));
  a_w_payload: assert property (@(posedge clk) disable iff (!rst_n)
    m_wvalid |-> busy && aw_sent && s_wvalid[owner]
                 && {m_wdata, m_wstrb, m_wlast} == {s_wdata[owner], s_wstrb[owner], s_wlast[owner]});
  // REQ-AWA-004 (legal environment only; LEN/LAST mismatch is an environment violation)
  a_no_w_after_final: assert property (@(posedge clk) disable iff (!rst_n)
    busy && aw_sent && l_beats == {1'b0, l_len} + 9'd1 |-> s_wready == 2'b00);
  // REQ-AWA-005 / VP-AWA-06,07
  a_b_owner_only: assert property (@(posedge clk) rst_n && s_bvalid != 2'b00 |-> busy && s_bvalid[owner] && $onehot(s_bvalid));
  a_b_owner_exact: assert property (@(posedge clk) disable iff (!rst_n)
    s_bvalid != 2'b00 |-> s_bvalid == (owner ? 2'b10 : 2'b01));
  a_b_payload: assert property (@(posedge clk) disable iff (!rst_n)
    s_bvalid != 2'b00 |-> m_bvalid && s_bid == m_bid && s_bresp == m_bresp);
  a_b_ready_owner: assert property (@(posedge clk) disable iff (!rst_n)
    m_bready |-> busy && s_bready[owner]);
  a_b_hold: assert property (@(posedge clk) disable iff (!rst_n)
    s_bvalid[0] && !s_bready[0] |=> s_bvalid[0] && $stable({s_bid, s_bresp}));
  a_b_hold_1: assert property (@(posedge clk) disable iff (!rst_n)
    s_bvalid[1] && !s_bready[1] |=> s_bvalid[1] && $stable({s_bid, s_bresp}));
  a_b_after_w: assert property (@(posedge clk) disable iff (!rst_n) m_bready |-> l_beats == {1'b0, l_len} + 9'd1);
  // REQ-AWA-007 / VP-AWA-08
  a_reset_quiet: assert property (@(posedge clk) !rst_n |->
    s_awready == 2'b00 && !m_awvalid && s_wready == 2'b00 && !m_wvalid && s_bvalid == 2'b00 && !m_bready);
endmodule

bind axi_write_arbiter axi_write_arbiter_sva #(.ID_W(ID_W), .ADDR_W(ADDR_W), .DATA_W(DATA_W)) u_sva (.*);
