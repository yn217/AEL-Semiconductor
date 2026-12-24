package env_pkg;
  class txn_a extends uvm_sequence_item;
  endclass
  class txn_b extends uvm_sequence_item;
  endclass
  class mon extends uvm_monitor;
    `uvm_component_utils(mon)
    uvm_analysis_port #(txn_a) ap;
  endclass
  class mon2 extends mon;
    `uvm_component_utils(mon2)
  endclass
  class chk extends uvm_scoreboard;
    `uvm_component_utils(chk)
    uvm_analysis_imp #(txn_b, chk) imp;
    function void write(txn_b t);
    endfunction
  endclass
  class env extends uvm_env;
    `uvm_component_utils(env)
    mon m0;
    mon m1;
    chk c;
    function void build_phase(uvm_phase phase);
      uvm_config_db#(int)::set(this, "m0", "depth", 4);
      uvm_config_db#(int)::set(this, "m1", "depth", 8);
      uvm_config_db#(int)::get(this, "", "depth", depth);
      uvm_config_db#(int)::get(this, "", name_var, depth);
      m0 = mon::type_id::create("m0", this);
      m1 = mon::type_id::create("m1", this);
      c = chk::type_id::create("c", this);
    endfunction
    function void connect_phase(uvm_phase phase);
      m0.ap.connect(c.imp);
    endfunction
    int depth;
  endclass
  class ovr_test extends uvm_test;
    `uvm_component_utils(ovr_test)
    function void build_phase(uvm_phase phase);
      mon::type_id::set_type_override(mon2::get_type());
      factory.set_type_override_by_type(mon::get_type(), mon2::get_type());
    endfunction
  endclass
endpackage
