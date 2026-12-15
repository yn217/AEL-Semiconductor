// Reference fixture, not product RTL. See specs/fifo.md.
module sync_fifo #(
  parameter int WIDTH = 32,
  parameter int DEPTH = 8,
  localparam int PTR_W = (DEPTH > 1) ? $clog2(DEPTH) : 1,
  localparam int OCC_W = (DEPTH > 1) ? $clog2(DEPTH + 1) : 1
) (
  input  logic             clk,
  input  logic             rst_n,
  input  logic             wr_en,
  input  logic [WIDTH-1:0] wr_data,
  input  logic             rd_en,
  output logic             full,
  output logic             empty,
  output logic             wr_accept,
  output logic             rd_accept,
  output logic             rd_valid,
  output logic [WIDTH-1:0] rd_data
);
  logic [WIDTH-1:0] mem [0:DEPTH-1];
  logic [PTR_W-1:0] wr_ptr, rd_ptr;
  logic [OCC_W-1:0] occupancy;

  assign full = (occupancy == OCC_W'(DEPTH));
  assign empty = (occupancy == '0);
  assign wr_accept = rst_n && wr_en && !full;
  assign rd_accept = rst_n && rd_en && !empty;

  function automatic logic [PTR_W-1:0] next_ptr(input logic [PTR_W-1:0] ptr);
    return (ptr == PTR_W'(DEPTH-1)) ? '0 : ptr + PTR_W'(1);
  endfunction

  always_ff @(posedge clk) begin : p_write
    if (!rst_n) begin
      wr_ptr <= '0;
    end else if (wr_accept) begin
      mem[wr_ptr] <= wr_data;
      wr_ptr <= next_ptr(wr_ptr);
    end
  end

  always_ff @(posedge clk) begin : p_read
    if (!rst_n) begin
      rd_ptr <= '0;
      rd_valid <= 1'b0;
      rd_data <= '0;
    end else begin
      rd_valid <= rd_accept;
      if (rd_accept) begin
        rd_data <= mem[rd_ptr];
        rd_ptr <= next_ptr(rd_ptr);
      end
    end
  end

  always_ff @(posedge clk) begin : p_occupancy
    if (!rst_n) begin
      occupancy <= '0;
    end else begin
      case ({wr_accept, rd_accept})
        2'b10: occupancy <= occupancy + OCC_W'(1);
        2'b01: occupancy <= occupancy - OCC_W'(1);
        default: occupancy <= occupancy;
      endcase
    end
  end
endmodule
