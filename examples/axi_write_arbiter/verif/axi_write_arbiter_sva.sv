// SVA for axi_write_arbiter (REM-037), written from specs/axi_write_arbiter.md using
// ports and a small independent ledger only (no RTL state names or registers).
// Bind: bind axi_write_arbiter axi_write_arbiter_sva #(.ID_W(ID_W),.ADDR_W(ADDR_W),.DATA_W(DATA_W)) u_sva (.*);
// Status: NOT elaborated or run (no SVA-capable simulator in this environment).
module axi_write_arbiter_sva #(parameter int ID_W = 4, parameter int ADDR_W = 32, parameter int DATA_W = 32)(
  input logic clk, rst_n,
  input logic [1:0] s_awvalid, s_awready, s_wvalid, s_wready, s_bvalid, s_bready,
  input logic [1:0][ID_W-1:0] s_awid,
  input logic [1:0][ADDR_W-1:0] s_awaddr,
  input logic [1:0][7:0] s_awlen,
  input logic [ID_W-1:0] m_awid,
  input logic [ADDR_W-1:0] m_awaddr,
  input logic [7:0] m_awlen,
  input logic m_awvalid, m_awready, m_wvalid, m_wready, m_bvalid, m_bready
);
  logic busy, aw_sent, own, l_ptr;
  logic [ID_W-1:0] l_id;
  logic [ADDR_W-1:0] l_addr;
  logic [7:0] l_len, l_beats;
  wire [1:0] aw_hs = s_awvalid & s_awready;
  wire b_hs = m_bvalid && m_bready;
  always_ff @(posedge clk) begin
    if (!rst_n) begin busy <= 0; aw_sent <= 0; own <= 0; l_beats <= 0; l_ptr <= 0; end
    else begin
      if (|aw_hs) begin
        busy <= 1; own <= aw_hs[1];
        l_id <= aw_hs[1] ? s_awid[1] : s_awid[0];
        l_addr <= aw_hs[1] ? s_awaddr[1] : s_awaddr[0];
        l_len <= aw_hs[1] ? s_awlen[1] : s_awlen[0];
        aw_sent <= 0; l_beats <= 0;
      end
      if (m_awvalid && m_awready) aw_sent <= 1;
      if (m_wvalid && m_wready) l_beats <= l_beats + 1;
      if (b_hs) begin busy <= 0; aw_sent <= 0; l_ptr <= ~own; end
    end
  end
  default clocking cb @(posedge clk); endclocking
  default disable iff (!rst_n);
  // REQ-AWA-001
  a_one_grant:     assert property ($onehot0(s_awready));
  a_no_grant_busy: assert property (busy |-> s_awready == 2'b00);
  a_rr:            assert property (!busy && s_awvalid == 2'b11 |-> s_awready == (l_ptr ? 2'b10 : 2'b01));
  // REQ-AWA-002
  a_aw_hold:    assert property (m_awvalid && !m_awready |=> m_awvalid && $stable({m_awid, m_awaddr, m_awlen}));
  a_aw_payload: assert property (m_awvalid |-> m_awid == l_id && m_awaddr == l_addr && m_awlen == l_len);
  // REQ-AWA-003
  a_w_after_aw:   assert property (s_wready != 0 |-> aw_sent);
  a_w_owner_only: assert property (s_wready != 0 |-> s_wready == (own ? 2'b10 : 2'b01));
  // REQ-AWA-004 (legal environment only; LEN/LAST mismatch is an environment violation)
  a_no_w_after_final: assert property (busy && aw_sent && l_beats == l_len + 8'd1 |-> s_wready == 2'b00);
  // REQ-AWA-005
  a_b_owner_only: assert property (s_bvalid != 0 |-> s_bvalid == (own ? 2'b10 : 2'b01));
  a_b_after_w:    assert property (m_bready |-> l_beats == l_len + 8'd1);
  // REQ-AWA-007
  a_reset_idle: assert property (@(posedge clk) !rst_n |-> s_awready == 0 && m_awvalid == 0
                                 && s_wready == 0 && s_bvalid == 0 && !m_bready);
endmodule
