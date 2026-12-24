// Evaluation fixture for M5, not product RTL. See specs/l2_mshr.md.
// 2 banks, 4 shared MSHR entries, 2 waiters per entry, 64-byte lines, read
// miss and refill only. The behaviour is split across req_ctrl, mshr_table,
// refill_ctrl and resp_ctrl so that one requirement spans several modules.
`timescale 1ns/100ps
module l2_mshr #(
  parameter int N = 4,
  parameter int WAITERS = 2,
  parameter int ID_W = 4,
  parameter int ADDR_W = 32,
  parameter int DATA_W = 512,
  localparam int OFFSET_W = 6,
  localparam int LINE_W = ADDR_W - OFFSET_W,
  localparam int E_W = $clog2(N),
  localparam int C_W = $clog2(WAITERS + 1),
  localparam int W_W = $clog2(WAITERS)
) (
  input  logic              clk,
  input  logic              rst_n,    // synchronous, active low
  // requests (read misses)
  input  logic              req_valid,
  output logic              req_ready,
  input  logic [ID_W-1:0]   req_id,
  /* verilator lint_off UNUSEDSIGNAL */  // the byte offset inside the line is unused
  input  logic [ADDR_W-1:0] req_addr,
  /* verilator lint_on UNUSEDSIGNAL */
  // memory commands, tagged with the entry
  output logic              mem_valid,
  input  logic              mem_ready,
  output logic [E_W-1:0]    mem_entry,
  output logic [LINE_W-1:0] mem_line,
  output logic              mem_bank,
  // refills, whole line at once
  input  logic              refill_valid,
  output logic              refill_ready,
  input  logic [E_W-1:0]    refill_entry,
  input  logic [DATA_W-1:0] refill_data,
  output logic              refill_violation,
  // responses to requesters
  output logic              resp_valid,
  input  logic              resp_ready,
  output logic [ID_W-1:0]   resp_id,
  output logic [DATA_W-1:0] resp_data
);
  wire [LINE_W-1:0] req_line = req_addr[ADDR_W-1:OFFSET_W];

  logic [N-1:0][1:0] st;
  logic [N-1:0][LINE_W-1:0] line;
  logic [N-1:0] bank, is_sent;
  logic [N-1:0][C_W-1:0] nwait;
  logic [N-1:0][WAITERS-1:0][ID_W-1:0] waiter;
  logic [N-1:0][DATA_W-1:0] data;

  logic alloc, merge, sent, refill, free;
  logic [E_W-1:0] req_entry, free_entry, resp_entry;
  logic [W_W-1:0] resp_waiter;

  l2_mshr_req_ctrl #(.N(N), .WAITERS(WAITERS), .LINE_W(LINE_W)) u_req_ctrl (
    .rst_n, .req_valid, .req_line, .st, .line, .nwait,
    .req_ready, .alloc, .merge, .entry(req_entry));

  l2_mshr_table #(.N(N), .WAITERS(WAITERS), .LINE_W(LINE_W), .ID_W(ID_W), .DATA_W(DATA_W))
  u_mshr_table (
    .clk, .rst_n, .alloc, .merge, .req_entry, .req_line, .req_id,
    .sent, .sent_entry(mem_entry), .refill, .refill_entry, .refill_data,
    .free, .free_entry, .st, .line, .bank, .is_sent, .nwait, .waiter, .data);

  l2_mshr_refill_ctrl #(.N(N)) u_refill_ctrl (
    .clk, .rst_n, .st, .is_sent, .mem_valid, .mem_ready, .mem_entry, .sent,
    .refill_valid, .refill_ready, .refill_entry, .refill, .refill_violation);

  l2_mshr_resp_ctrl #(.N(N), .WAITERS(WAITERS)) u_resp_ctrl (
    .clk, .rst_n, .st, .nwait, .resp_valid, .resp_ready, .resp_entry,
    .resp_waiter, .free, .free_entry);

  assign mem_line = line[mem_entry];
  assign mem_bank = bank[mem_entry];
  assign resp_id = waiter[resp_entry][resp_waiter];
  assign resp_data = data[resp_entry];
endmodule
