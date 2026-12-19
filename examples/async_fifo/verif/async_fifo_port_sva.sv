// Port-level SVA for the async FIFO evaluation fixture (L29, REM-036).
// Bound to async_fifo; uses ports only, never pointers or synchronizer stages.
// A failure prints "SVA_FAIL <name> <tick>" and the run continues, so the
// oracle can report it next to its own checkpoints.
`timescale 1ns/100ps
module async_fifo_port_sva #(parameter int WIDTH = 32) (
  input logic wclk, wr_en, full, wr_accept, w_ready,
  input logic rclk, rd_en, empty, rd_accept, rd_valid, r_ready,
  input logic [WIDTH-1:0] rd_data
);
  function automatic longint tick();
    return longint'($realtime * 10.0 + 0.5);
  endfunction

  // REQ-AF-001: local acceptance in each domain.
  a_write_local: assert property (@(posedge wclk) wr_accept == (w_ready && wr_en && !full))
    else $display("SVA_FAIL a_write_local %0d", tick());
  a_read_local: assert property (@(posedge rclk) rd_accept == (r_ready && rd_en && !empty))
    else $display("SVA_FAIL a_read_local %0d", tick());
  // REQ-AF-005: registered response follows the accepted read; data held otherwise.
  a_valid_follows: assert property (@(posedge rclk) disable iff (!r_ready)
      $past(r_ready) |-> rd_valid == $past(rd_accept))
    else $display("SVA_FAIL a_valid_follows %0d", tick());
  a_data_held: assert property (@(posedge rclk) disable iff (!r_ready)
      ($past(r_ready) && !$past(rd_accept)) |-> $stable(rd_data))
    else $display("SVA_FAIL a_data_held %0d", tick());
  // REQ-AF-006: nothing is accepted before the domain is ready.
  a_no_write_before_ready: assert property (@(posedge wclk) !w_ready |-> !wr_accept)
    else $display("SVA_FAIL a_no_write_before_ready %0d", tick());
  a_no_read_before_ready: assert property (@(posedge rclk) !r_ready |-> !rd_accept)
    else $display("SVA_FAIL a_no_read_before_ready %0d", tick());
endmodule

bind async_fifo async_fifo_port_sva #(.WIDTH(WIDTH)) u_port_sva (.*);
