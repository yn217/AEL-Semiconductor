// Evaluation fixture for M3, not product RTL. See specs/async_fifo.md.
// Not signed off for CDC: Gray bus skew/max-delay and RDC are checked elsewhere
// (REQ-AF-003, REQ-AF-006). The spec leaves the exact flag release cycle open;
// this fixture uses combinational flags from registered local pointers and the
// second synchronizer stage.
`timescale 1ns/100ps
module async_fifo #(
  parameter int WIDTH = 32,
  parameter int DEPTH = 8,
  localparam int ADDR_W = $clog2(DEPTH),
  localparam int PTR_W = ADDR_W + 1
) (
  // write domain
  input  logic             wclk,
  input  logic             wr_en,
  input  logic [WIDTH-1:0] wr_data,
  output logic             full,
  output logic             wr_accept,
  output logic             w_ready,
  // read domain
  input  logic             rclk,
  input  logic             rd_en,
  output logic             empty,
  output logic             rd_accept,
  output logic             rd_valid,
  output logic [WIDTH-1:0] rd_data,
  output logic             r_ready,
  // common
  input  logic             arst_n
);
  // Section 1: DEPTH must be a power of two and at least 4.
  if (DEPTH < 4 || (DEPTH & (DEPTH - 1)) != 0) begin : g_depth_check
    $error("async_fifo: DEPTH must be a power of two >= 4");
  end

  function automatic logic [PTR_W-1:0] bin2gray(input logic [PTR_W-1:0] b);
    return b ^ (b >> 1);
  endfunction

  // REQ-AF-006: common asynchronous assert, synchronous deassert per domain.
  logic [1:0] wrst_sync, rrst_sync;
  always_ff @(posedge wclk or negedge arst_n) begin : p_wrst_sync
    if (!arst_n) wrst_sync <= '0;
    else         wrst_sync <= {wrst_sync[0], 1'b1};
  end
  always_ff @(posedge rclk or negedge arst_n) begin : p_rrst_sync
    if (!arst_n) rrst_sync <= '0;
    else         rrst_sync <= {rrst_sync[0], 1'b1};
  end
  assign w_ready = wrst_sync[1];
  assign r_ready = rrst_sync[1];

  logic [WIDTH-1:0] mem [0:DEPTH-1];

  // Pointers. Each Gray pointer crosses to the other domain only through a
  // two-stage synchronizer: wq1/wq2 in wclk, rq1/rq2 in rclk.
  logic [PTR_W-1:0] wbin, wgray;
  logic [PTR_W-1:0] wq1_rgray, wq2_rgray;  // read Gray pointer synchronized into wclk
  logic [PTR_W-1:0] rbin, rgray;
  logic [PTR_W-1:0] rq1_wgray, rq2_wgray;  // write Gray pointer synchronized into rclk

  // ---- write domain ----

  // REQ-AF-004: full when the write pointer is DEPTH ahead of the observed read
  // pointer: in Gray code the two MSBs differ and the rest are equal.
  assign full = (wgray == {~wq2_rgray[PTR_W-1:PTR_W-2], wq2_rgray[PTR_W-3:0]});
  // REQ-AF-001: local acceptance only.
  assign wr_accept = w_ready && wr_en && !full;

  // REQ-AF-002: binary pointer advances only on acceptance, Gray registered in the sender.
  always_ff @(posedge wclk or negedge w_ready) begin : p_wptr
    if (!w_ready) begin
      wbin <= '0;
      wgray <= '0;
    end else if (wr_accept) begin
      wbin <= wbin + 1'b1;
      wgray <= bin2gray(wbin + 1'b1);
    end
  end

  always_ff @(posedge wclk) begin : p_wmem
    if (wr_accept) mem[wbin[ADDR_W-1:0]] <= wr_data;
  end

  // REQ-AF-003: two stages; only the second stage is used by logic.
  always_ff @(posedge wclk or negedge w_ready) begin : p_sync_r2w
    if (!w_ready) begin
      wq1_rgray <= '0;
      wq2_rgray <= '0;
    end else begin
      wq1_rgray <= rgray;
      wq2_rgray <= wq1_rgray;
    end
  end

  // ---- read domain ----

  // REQ-AF-004: empty when the observed write pointer equals the read pointer.
  assign empty = (rgray == rq2_wgray);
  assign rd_accept = r_ready && rd_en && !empty;

  always_ff @(posedge rclk or negedge r_ready) begin : p_rptr
    if (!r_ready) begin
      rbin <= '0;
      rgray <= '0;
    end else if (rd_accept) begin
      rbin <= rbin + 1'b1;
      rgray <= bin2gray(rbin + 1'b1);
    end
  end

  // REQ-AF-005: registered response; data held when no read is accepted.
  always_ff @(posedge rclk or negedge r_ready) begin : p_rdata
    if (!r_ready) begin
      rd_valid <= 1'b0;
      rd_data <= '0;
    end else begin
      rd_valid <= rd_accept;
      if (rd_accept) rd_data <= mem[rbin[ADDR_W-1:0]];
    end
  end

  always_ff @(posedge rclk or negedge r_ready) begin : p_sync_w2r
    if (!r_ready) begin
      rq1_wgray <= '0;
      rq2_wgray <= '0;
    end else begin
      rq1_wgray <= wgray;
      rq2_wgray <= rq1_wgray;
    end
  end
endmodule
