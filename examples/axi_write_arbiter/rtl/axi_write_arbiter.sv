// Evaluation fixture for M3, not product RTL. See specs/axi_write_arbiter.md.
// Two initiators, one target, AXI4-like AW/W/B with INCR bursts and one
// transaction outstanding. No claim of full AXI4 compliance. LEN/LAST and BID
// mismatches are environment violations whose recovery the spec leaves open
// (REQ-AWA-004/005); this fixture neither diagnoses nor recovers from them.
`timescale 1ns/100ps
module axi_write_arbiter #(
  parameter int ID_W = 4,
  parameter int ADDR_W = 32,
  parameter int DATA_W = 32,
  localparam int STRB_W = DATA_W / 8
) (
  input  logic                          clk,
  input  logic                          rst_n,   // synchronous, active low
  // initiators (index 0 and 1)
  input  logic [1:0]                    s_awvalid,
  output logic [1:0]                    s_awready,
  input  logic [1:0][ID_W-1:0]          s_awid,
  input  logic [1:0][ADDR_W-1:0]        s_awaddr,
  input  logic [1:0][7:0]               s_awlen,
  input  logic [1:0][2:0]               s_awsize,
  input  logic [1:0][1:0]               s_awburst,
  input  logic [1:0]                    s_wvalid,
  output logic [1:0]                    s_wready,
  input  logic [1:0][DATA_W-1:0]        s_wdata,
  input  logic [1:0][STRB_W-1:0]        s_wstrb,
  input  logic [1:0]                    s_wlast,
  output logic [1:0]                    s_bvalid,
  input  logic [1:0]                    s_bready,
  output logic [ID_W-1:0]               s_bid,
  output logic [1:0]                    s_bresp,
  // target
  output logic                          m_awvalid,
  input  logic                          m_awready,
  output logic [ID_W-1:0]               m_awid,
  output logic [ADDR_W-1:0]             m_awaddr,
  output logic [7:0]                    m_awlen,
  output logic [2:0]                    m_awsize,
  output logic [1:0]                    m_awburst,
  output logic                          m_wvalid,
  input  logic                          m_wready,
  output logic [DATA_W-1:0]             m_wdata,
  output logic [STRB_W-1:0]             m_wstrb,
  output logic                          m_wlast,
  input  logic                          m_bvalid,
  output logic                          m_bready,
  input  logic [ID_W-1:0]               m_bid,
  input  logic [1:0]                    m_bresp
);
  typedef enum logic [1:0] {IDLE, AW_PENDING, WRITE, RESP} state_t;
  state_t state;
  logic owner;        // valid while state != IDLE
  logic rr_ptr;       // initiator preferred when both request
  logic [7:0] beats;  // accepted W beats of the current transaction

  // AW pending payload register (REQ-AWA-001/002).
  logic [ID_W-1:0] aw_id;
  logic [ADDR_W-1:0] aw_addr;
  logic [7:0] aw_len;
  logic [2:0] aw_size;
  logic [1:0] aw_burst;

  // REQ-AWA-007: every handshake is held off while reset is asserted.
  // REQ-AWA-001: select only in IDLE; round robin when both request.
  logic grant_valid, grant;
  always_comb begin
    grant_valid = rst_n && (state == IDLE) && (s_awvalid != 2'b00);
    grant = s_awvalid[rr_ptr] ? rr_ptr : ~rr_ptr;
  end
  always_comb begin
    s_awready = 2'b00;
    if (grant_valid) s_awready[grant] = 1'b1;
  end
  wire aw_in_hs = grant_valid && s_awvalid[grant];

  // REQ-AWA-002: present the held payload to the target.
  assign m_awvalid = rst_n && (state == AW_PENDING);
  assign m_awid = aw_id;
  assign m_awaddr = aw_addr;
  assign m_awlen = aw_len;
  assign m_awsize = aw_size;
  assign m_awburst = aw_burst;
  wire aw_out_hs = m_awvalid && m_awready;

  // REQ-AWA-003: only the owner's W passes, and only after AW was sent.
  wire w_open = rst_n && (state == WRITE);
  assign m_wvalid = w_open && s_wvalid[owner];
  assign m_wdata = s_wdata[owner];
  assign m_wstrb = s_wstrb[owner];
  assign m_wlast = s_wlast[owner];
  always_comb begin
    s_wready = 2'b00;
    if (w_open) s_wready[owner] = m_wready;
  end
  wire w_hs = m_wvalid && m_wready;
  // REQ-AWA-004: release on the counted final beat, not on WLAST presented.
  wire w_final = w_hs && (beats == aw_len);

  // REQ-AWA-005: B goes to the owner only.
  wire b_open = rst_n && (state == RESP);
  always_comb begin
    s_bvalid = 2'b00;
    if (b_open) s_bvalid[owner] = m_bvalid;
  end
  assign s_bid = m_bid;
  assign s_bresp = m_bresp;
  assign m_bready = b_open && s_bready[owner];
  wire b_hs = m_bvalid && m_bready;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      // REQ-AWA-007: the pending AW and owner are discarded.
      state <= IDLE;
      owner <= 1'b0;
      rr_ptr <= 1'b0;
      beats <= '0;
      aw_id <= '0;
      aw_addr <= '0;
      aw_len <= '0;
      aw_size <= '0;
      aw_burst <= '0;
    end else begin
      case (state)
        IDLE: if (aw_in_hs) begin
          state <= AW_PENDING;
          owner <= grant;
          aw_id <= s_awid[grant];
          aw_addr <= s_awaddr[grant];
          aw_len <= s_awlen[grant];
          aw_size <= s_awsize[grant];
          aw_burst <= s_awburst[grant];
        end
        AW_PENDING: if (aw_out_hs) begin
          state <= WRITE;
          beats <= '0;
        end
        WRITE: if (w_final) state <= RESP;
               else if (w_hs) beats <= beats + 8'd1;
        RESP: if (b_hs) begin
          // REQ-AWA-006: the completed owner goes to the back.
          state <= IDLE;
          rr_ptr <= ~owner;
        end
        default: state <= IDLE;
      endcase
    end
  end
endmodule
