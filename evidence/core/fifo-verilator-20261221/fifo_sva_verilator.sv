// Draft properties; simulator execution is not yet recorded.
// The |=> consequent observes the registered post-update value
// at the next sampled posedge. Reset in the antecedent is synchronous.
module fifo_sva #(
  parameter int WIDTH = 32,
  parameter int DEPTH = 8,
  localparam int PTR_W = (DEPTH > 1) ? $clog2(DEPTH) : 1,
  localparam int OCC_W = (DEPTH > 1) ? $clog2(DEPTH + 1) : 1
) (
  input logic clk, rst_n, wr_en, rd_en, full, empty,
  input logic wr_accept, rd_accept, rd_valid,
  input logic [WIDTH-1:0] rd_data,
  input logic [PTR_W-1:0] wr_ptr, rd_ptr,
  input logic [OCC_W-1:0] occupancy,
  input logic [WIDTH-1:0] mem [0:DEPTH-1]
);
  a_full_reject: assert property (@(posedge clk)
    rst_n && full && wr_en |-> !wr_accept);
  a_empty_reject: assert property (@(posedge clk)
    rst_n && empty && rd_en |-> !rd_accept);
  a_write_hold: assert property (@(posedge clk)
    rst_n && !wr_accept |=> $stable(wr_ptr));
  a_read_hold: assert property (@(posedge clk)
    rst_n && !rd_accept |=> $stable(rd_ptr));
  for (genvar i = 0; i < DEPTH; i++) begin : g_mem_hold
    wire [WIDTH-1:0] cell_value = mem[i];
    logic [WIDTH-1:0] previous_cell;
    always_ff @(posedge clk) previous_cell <= cell_value;
    a_mem_hold: assert property (@(posedge clk)
      rst_n && !wr_accept |=> cell_value == previous_cell);
  end
  a_full_simultaneous: assert property (@(posedge clk)
    rst_n && full && wr_en && rd_en |-> !wr_accept && rd_accept);
  a_empty_simultaneous: assert property (@(posedge clk)
    rst_n && empty && wr_en && rd_en |-> wr_accept && !rd_accept);
  a_occ_update: assert property (@(posedge clk)
    rst_n |=> int'(occupancy) ==
      int'($past(occupancy)) + int'($past(wr_accept)) - int'($past(rd_accept)));
  a_reset: assert property (@(posedge clk)
    !rst_n |=> occupancy == '0 && wr_ptr == '0 && rd_ptr == '0 &&
      !rd_valid && rd_data == '0 && empty && !full);
  a_reset_admission: assert property (@(posedge clk)
    !rst_n |-> !wr_accept && !rd_accept);
  a_write_wrap: assert property (@(posedge clk)
    rst_n && wr_accept && wr_ptr == PTR_W'(DEPTH-1) |=> wr_ptr == '0);
  a_read_wrap: assert property (@(posedge clk)
    rst_n && rd_accept && rd_ptr == PTR_W'(DEPTH-1) |=> rd_ptr == '0);
  a_read_valid: assert property (@(posedge clk)
    rst_n |=> rd_valid == $past(rd_accept));
  a_read_data_hold: assert property (@(posedge clk)
    rst_n && !rd_accept |=> $stable(rd_data));
  c_sael_a_full_reject: cover property (@(posedge clk) (rst_n && full && wr_en));
  c_sael_a_empty_reject: cover property (@(posedge clk) (rst_n && empty && rd_en));
  c_sael_a_write_hold: cover property (@(posedge clk) (rst_n && !wr_accept));
  c_sael_a_read_hold: cover property (@(posedge clk) (rst_n && !rd_accept));
  c_sael_a_mem_hold: cover property (@(posedge clk) (rst_n && !wr_accept));
  c_sael_a_full_simultaneous: cover property (@(posedge clk) (rst_n && full && wr_en && rd_en));
  c_sael_a_empty_simultaneous: cover property (@(posedge clk) (rst_n && empty && wr_en && rd_en));
  c_sael_a_occ_update: cover property (@(posedge clk) (rst_n));
  c_sael_a_reset: cover property (@(posedge clk) (!rst_n));
  c_sael_a_reset_admission: cover property (@(posedge clk) (!rst_n));
  c_sael_a_write_wrap: cover property (@(posedge clk) (rst_n && wr_accept && wr_ptr == PTR_W'(DEPTH-1)));
  c_sael_a_read_wrap: cover property (@(posedge clk) (rst_n && rd_accept && rd_ptr == PTR_W'(DEPTH-1)));
  c_sael_a_read_valid: cover property (@(posedge clk) (rst_n));
  c_sael_a_read_data_hold: cover property (@(posedge clk) (rst_n && !rd_accept));
endmodule

bind sync_fifo fifo_sva #(.WIDTH(WIDTH), .DEPTH(DEPTH)) u_fifo_sva (
  .clk(clk), .rst_n(rst_n), .wr_en(wr_en), .rd_en(rd_en),
  .full(full), .empty(empty), .wr_accept(wr_accept), .rd_accept(rd_accept),
  .rd_valid(rd_valid), .rd_data(rd_data), .wr_ptr(wr_ptr), .rd_ptr(rd_ptr),
  .occupancy(occupancy), .mem(mem)
);
