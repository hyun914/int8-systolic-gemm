// Exercise partial tiles, wider beats, signed inputs and deterministic stalls.
const {makeTrace}=require('../dist/sim.js');
const assert=require('node:assert/strict');
let cases=0;
for(let rows=1;rows<=4;rows++)for(let cols=1;cols<=4;cols++)
for(const width of [1,2,4])for(const k of [1,3,7]){
  const t=makeTrace({rows,cols,m:rows+1,n:cols+1,k,width,latency:3,stall:47,negative:true});
  assert.equal(t.stats.correct,true);assert.equal(t.stats.cyclesMatch,true);
  assert.equal(t.stats.macs,t.config.m*t.config.n*k);
  for(let i=1;i<t.frames.length;i++){
    const prev=t.frames[i-1],cur=t.frames[i];
    if(prev.req.valid&&!prev.req.ready){assert.equal(cur.req.valid,true);assert.equal(cur.req.addr,prev.req.addr);}
    if(prev.store.valid&&!prev.store.ready){assert.equal(cur.store.valid,true);assert.equal(cur.store.addr,prev.store.addr);assert.equal(cur.store.data,prev.store.data);}
  }
  cases++;
}
assert.throws(()=>makeTrace({A:[[128,0],[0,0]]}),/INT8/);
assert.throws(()=>makeTrace({width:3}));
assert.throws(()=>makeTrace({k:0}));
console.log(`PASS ${cases} configurations: signed values, partial tiles, cycles, MAC counts, handshake holds; invalid inputs rejected`);
