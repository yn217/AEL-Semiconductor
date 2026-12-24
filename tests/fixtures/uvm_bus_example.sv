`include "uvm_macros.svh"
`define BUS_DEPTH 4
package bus_pkg;
  import uvm_pkg::*;
  class bus_txn extends uvm_sequence_item;
    rand bit [31:0] addr;
    `uvm_object_utils_begin(bus_txn)
      `uvm_field_int(addr, UVM_ALL_ON)
    `uvm_object_utils_end
  endclass
  class bus_base_seq extends uvm_sequence #(bus_txn);
    `uvm_object_utils(bus_base_seq)
    task body();
      bus_txn t;
      `uvm_do(t)
      `uvm_info("SEQ", "done", UVM_LOW)
    endtask
  endclass
  class bus_burst_seq extends bus_base_seq;
    `uvm_object_utils(bus_burst_seq)
  endclass
  class bus_monitor extends uvm_monitor;
    `uvm_component_utils(bus_monitor)
    uvm_analysis_port #(bus_txn) ap;
    function void build_phase(uvm_phase phase);
      ap = new("ap", this);
    endfunction
  endclass
  class bus_agent extends uvm_agent;
    `uvm_component_utils(bus_agent)
    bus_monitor mon;
    function void build_phase(uvm_phase phase);
      mon = bus_monitor::type_id::create("mon", this);
    endfunction
  endclass
  class bus_scoreboard extends uvm_scoreboard;
    `uvm_component_utils(bus_scoreboard)
  endclass
  class bus_cov extends uvm_subscriber #(bus_txn);
    covergroup cg_addr;
      cp_low: coverpoint addr[3:0];
      cp_high: coverpoint addr[7:4];
      x: cross cp_low, cp_high;
    endgroup
    covergroup cg_len;
      cp_len: coverpoint len;
    endgroup
    bit [31:0] addr;
    int len;
  endclass
  class bus_env extends uvm_env;
    `uvm_component_utils(bus_env)
    bus_agent agent;
    bus_scoreboard sb;
  endclass
`ifdef BUS_EXTRA
  class bus_extra_test extends uvm_test;
    `uvm_component_utils(bus_extra_test)
  endclass
`endif
endpackage
