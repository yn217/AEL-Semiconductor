`include "uvm_macros.svh"
package fifo_pkg;
  class fifo_item extends uvm_sequence_item;
    `uvm_object_utils(fifo_item)
  endclass
  class fifo_seq extends uvm_sequence #(fifo_item);
    `uvm_object_utils(fifo_seq)
    virtual task body();
      fifo_item req;
      start_item(req);
      finish_item(req);
    endtask
  endclass
  class fifo_driver extends uvm_driver #(fifo_item);
    `uvm_component_utils(fifo_driver)
    virtual function void build_phase(uvm_phase phase);
      super.build_phase(phase);
      uvm_config_db#(int)::get(null, "", "depth", depth);
    endfunction
    task run_phase(uvm_phase phase);
      seq_item_port.get_next_item(req);
      seq_item_port.item_done();
    endtask
    int depth;
    fifo_item req;
  endclass
  class fifo_cov extends uvm_subscriber #(fifo_item);
    covergroup cg;
      cp: coverpoint depth;
    endgroup
    int depth;
  endclass
  class fifo_test extends uvm_test;
    `uvm_component_utils(fifo_test)
  endclass
endpackage
