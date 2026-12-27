class role_seq extends uvm_sequence #(role_item);
  `uvm_object_utils(role_seq)
  task body();
    role_item item;
    item = role_item::type_id::create("item");
    start_item(item);
    finish_item(item);
  endtask
endclass

class role_drv extends uvm_driver #(role_item);
  `uvm_component_utils(role_drv)
  task run_phase(uvm_phase phase);
    seq_item_port.get_next_item(req);
    seq_item_port.item_done();
  endtask
endclass

class role_mon extends uvm_monitor;
  `uvm_component_utils(role_mon)
  uvm_analysis_port #(role_item) ap;
  task run_phase(uvm_phase phase);
    ap.write(txn);
  endtask
endclass

class role_sb extends uvm_scoreboard;
  `uvm_component_utils(role_sb)
  function void compare_data(role_item a);
  endfunction
endclass

class role_env extends uvm_env;
  `uvm_component_utils(role_env)
  function void build_phase(uvm_phase phase);
    uvm_config_db#(int)::set(this, "*", "depth", 4);
    drv = role_drv::type_id::create("drv", this);
  endfunction
endclass
