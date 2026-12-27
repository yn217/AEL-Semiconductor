// Additional read-only verification fixture for REM-036.
module async_fifo_reset_cdc_sva #(parameter int PTR_W = 4) (
  input logic wclk, rclk, arst_n, w_ready, r_ready, wr_accept, rd_accept,
  input logic [PTR_W-1:0] wgray, rgray, wq1_rgray, rq1_wgray
);
  a_write_reset: assert property (@(posedge wclk)
    !arst_n |-> !w_ready && !wr_accept);
  a_read_reset: assert property (@(posedge rclk)
    !arst_n |-> !r_ready && !rd_accept);
  a_read_sync_sample: assert property (@(posedge wclk) disable iff (!w_ready)
    1'b1 |=> wq1_rgray == $past(rgray));
  a_write_sync_sample: assert property (@(posedge rclk) disable iff (!r_ready)
    1'b1 |=> rq1_wgray == $past(wgray));
endmodule

bind async_fifo async_fifo_reset_cdc_sva #(.PTR_W(PTR_W)) u_reset_cdc_sva (.*);
