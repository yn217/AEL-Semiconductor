// L2 MSHR entry table: state, line, bank, waiter FIFO, command-sent flag and
// refill data per entry. All updates come from the controllers as events.
`timescale 1ns/100ps
module l2_mshr_table #(
  parameter int N = 4,
  parameter int WAITERS = 2,
  parameter int LINE_W = 26,
  parameter int ID_W = 4,
  parameter int DATA_W = 512,
  localparam int E_W = $clog2(N),
  localparam int C_W = $clog2(WAITERS + 1)
) (
  input  logic                              clk,
  input  logic                              rst_n,
  // request events
  input  logic                              alloc,
  input  logic                              merge,
  input  logic [E_W-1:0]                    req_entry,
  input  logic [LINE_W-1:0]                 req_line,
  input  logic [ID_W-1:0]                   req_id,
  // memory command accepted
  input  logic                              sent,
  input  logic [E_W-1:0]                    sent_entry,
  // refill accepted
  input  logic                              refill,
  input  logic [E_W-1:0]                    refill_entry,
  input  logic [DATA_W-1:0]                 refill_data,
  // last response accepted
  input  logic                              free,
  input  logic [E_W-1:0]                    free_entry,
  // state
  output logic [N-1:0][1:0]                 st,
  output logic [N-1:0][LINE_W-1:0]          line,
  output logic [N-1:0]                      bank,
  output logic [N-1:0]                      is_sent,
  output logic [N-1:0][C_W-1:0]             nwait,
  output logic [N-1:0][WAITERS-1:0][ID_W-1:0] waiter,
  output logic [N-1:0][DATA_W-1:0]          data
);
  always_ff @(posedge clk) begin
    if (!rst_n) begin
      // REQ-MSHR-007: every entry FREE; sent and response state cleared.
      st <= '0;
      is_sent <= '0;
      nwait <= '0;
    end else begin
      for (int e = 0; e < N; e++) begin
        if (alloc && req_entry == E_W'(e)) begin
          st[e] <= 2'd1;
          line[e] <= req_line;
          bank[e] <= req_line[0];
          is_sent[e] <= 1'b0;
          nwait[e] <= C_W'(1);
          waiter[e][0] <= req_id;
        end
        // REQ-MSHR-006: a merge on the refill edge still joins the waiter list.
        if (merge && req_entry == E_W'(e)) begin
          nwait[e] <= nwait[e] + C_W'(1);
          waiter[e][nwait[e][$clog2(WAITERS)-1:0]] <= req_id;
        end
        if (sent && sent_entry == E_W'(e)) is_sent[e] <= 1'b1;
        if (refill && refill_entry == E_W'(e)) begin
          st[e] <= 2'd2;
          data[e] <= refill_data;
        end
        if (free && free_entry == E_W'(e)) st[e] <= 2'd0;
      end
    end
  end
endmodule
