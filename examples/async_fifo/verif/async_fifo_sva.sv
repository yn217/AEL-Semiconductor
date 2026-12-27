// Evaluation assertions for the default RTL implementation. Physical CDC and
// reset-domain safety require separate analysis.
module async_fifo_sva #(
  parameter int WIDTH = 32,
  parameter int PTR_W = 4
) (
  input logic wclk, rclk, arst_n, w_ready, r_ready,
  input logic wr_en, rd_en, full, empty, wr_accept, rd_accept, rd_valid,
  input logic [WIDTH-1:0] rd_data,
  input logic [PTR_W-1:0] wbin, rbin, wgray, rgray,
  input logic [PTR_W-1:0] wq1_rgray, wq2_rgray, rq1_wgray, rq2_wgray
);
  a_write_reset: assert property (@(posedge wclk)
    !arst_n |-> !w_ready && !wr_accept);
  a_read_reset: assert property (@(posedge rclk)
    !arst_n |-> !r_ready && !rd_accept);
  a_write_accept: assert property (@(posedge wclk)
    wr_accept == (w_ready && wr_en && !full));
  a_read_accept: assert property (@(posedge rclk)
    rd_accept == (r_ready && rd_en && !empty));
  a_full_flag: assert property (@(posedge wclk) disable iff (!w_ready)
    full == (wgray == {~wq2_rgray[PTR_W-1:PTR_W-2], wq2_rgray[PTR_W-3:0]}));
  a_empty_flag: assert property (@(posedge rclk) disable iff (!r_ready)
    empty == (rgray == rq2_wgray));
  a_write_step: assert property (@(posedge wclk) disable iff (!w_ready)
    wr_accept |=> wbin == $past(wbin) + PTR_W'(1));
  a_write_hold: assert property (@(posedge wclk) disable iff (!w_ready)
    !wr_accept |=> $stable(wbin));
  a_read_step: assert property (@(posedge rclk) disable iff (!r_ready)
    rd_accept |=> rbin == $past(rbin) + PTR_W'(1));
  a_read_hold: assert property (@(posedge rclk) disable iff (!r_ready)
    !rd_accept |=> $stable(rbin));
  a_write_gray: assert property (@(posedge wclk) disable iff (!w_ready)
    wgray == (wbin ^ (wbin >> 1)));
  a_read_gray: assert property (@(posedge rclk) disable iff (!r_ready)
    rgray == (rbin ^ (rbin >> 1)));
  a_write_gray_step: assert property (@(posedge wclk) disable iff (!w_ready)
    1'b1 |=> $onehot0(wgray ^ $past(wgray)));
  a_read_gray_step: assert property (@(posedge rclk) disable iff (!r_ready)
    1'b1 |=> $onehot0(rgray ^ $past(rgray)));
  a_read_sync: assert property (@(posedge wclk) disable iff (!w_ready)
    1'b1 |=> wq2_rgray == $past(wq1_rgray));
  a_write_sync: assert property (@(posedge rclk) disable iff (!r_ready)
    1'b1 |=> rq2_wgray == $past(rq1_wgray));
  a_read_sync_sample: assert property (@(posedge wclk) disable iff (!w_ready)
    1'b1 |=> wq1_rgray == $past(rgray));
  a_write_sync_sample: assert property (@(posedge rclk) disable iff (!r_ready)
    1'b1 |=> rq1_wgray == $past(wgray));
  a_read_valid: assert property (@(posedge rclk) disable iff (!r_ready)
    1'b1 |=> rd_valid == $past(rd_accept));
  a_read_data_hold: assert property (@(posedge rclk) disable iff (!r_ready)
    !rd_accept |=> $stable(rd_data));
endmodule

bind async_fifo async_fifo_sva #(.WIDTH(WIDTH), .PTR_W(PTR_W)) u_async_fifo_sva (.*);
