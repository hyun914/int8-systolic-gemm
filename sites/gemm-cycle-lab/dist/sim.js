/* Educational cycle model of the checked-in RTL. No network or dependencies.
 * Each frame is sampled immediately BEFORE one rising edge. PE.after, acc,
 * banksA/B, result and *After fields show the values AFTER that same edge.
 * Unknown bank bytes are null; invalid bytes must never be interpreted as MACs.
 */
(function (root) {
  'use strict';
  const copy = x => JSON.parse(JSON.stringify(x));
  const matrix = (r, c, v) => Array.from({length:r}, () => Array(c).fill(v));
  const presets = [
    {id:'basic', label:'2×2 · 손 계산', config:{rows:2,cols:2,m:2,n:2,k:2,width:1,latency:1,stall:0}},
    {id:'array4', label:'4×4 · 파동 전파', config:{rows:4,cols:4,m:4,n:4,k:4,width:1,latency:1,stall:0}},
    {id:'partial', label:'경계 타일 · K=5, W=4', config:{rows:2,cols:3,m:3,n:5,k:5,width:4,latency:1,stall:0}},
    {id:'stall', label:'메모리 지연 · ready 정지', config:{rows:2,cols:2,m:2,n:2,k:3,width:1,latency:3,stall:30}},
    {id:'signed', label:'음수 INT8 · 부호 확장', config:{rows:2,cols:2,m:2,n:2,k:2,width:1,latency:1,stall:0,negative:true}}
  ];
  function normalize(raw) {
    const c = Object.assign({}, presets[0].config, raw || {});
    for (const key of ['rows','cols','m','n','k','width','latency','stall']) {
      if (!Number.isInteger(c[key])) throw Error(key+' must be an integer');
    }
    if(c.rows<1 || c.rows>8 || c.cols<1 || c.cols>8 || c.m<1 || c.m>16 || c.n<1 || c.n>16 || c.k<1 || c.k>64)
      throw Error('지원 범위: 배열 1..8, M/N 1..16, K 1..64');
    if(![1,2,4,8,16,32].includes(c.width)) throw Error('W는 1, 2, 4, 8, 16, 32 중 하나여야 합니다.');
    if(c.latency<1 || c.latency>32 || c.stall<0 || c.stall>90) throw Error('L은 1..32, stall은 0..90% 범위입니다.');
    c.baseA=100; c.baseB=4096; c.baseC=16384;
    return c;
  }
  function initSeq(addr) {return {phase_b:false,lane:0,k:0,cnt:0,addr,finished:false};}
  function seqView(s,c) {return Object.assign({},s,{cnt:Math.min(c.width,c.k-s.k)});}
  function advance(s,c,rv,cv,bStart) {
    const n=copy(s), left=c.k-s.k;
    if(s.finished) return n;
    if(left>c.width) {n.k+=c.width;n.addr+=c.width;}
    else if(s.lane !== (s.phase_b?cv:rv)-1) {n.k=0;n.lane++;n.addr+=left;}
    else if(!s.phase_b) {n.phase_b=true;n.lane=0;n.k=0;n.addr=bStart;}
    else n.finished=true;
    return n;
  }
  function ready(cycle,percent,salt) {
    // Deterministic hash, independent for request and write channels.
    let x=Math.imul(cycle+1+salt,0x45d9f3b);x=Math.imul(x^(x>>>16),0x45d9f3b);x=(x^(x>>>16))>>>0;
    return x%100>=percent;
  }
  function makeTrace(raw) {
    const c=normalize(raw), R=c.rows,C=c.cols,K=c.k;
    let A=c.A?copy(c.A):Array.from({length:c.m},(_,r)=>Array.from({length:K},(_,k)=>((r*K+k)%9)+1));
    let B=c.B?copy(c.B):Array.from({length:K},(_,k)=>Array.from({length:c.n},(_,col)=>((k*c.n+col+4)%9)+1));
    if(c.negative && !c.A && !c.B) {A=A.map((row,r)=>row.map((v,k)=>(r+k)%2?-v:v));B=B.map((row,k)=>row.map((v,col)=>(k+col)%2?v:-v));}
    for(const [name,mat,rn,cn] of [['A',A,c.m,K],['B',B,K,c.n]]) {
      if(!Array.isArray(mat) || mat.length!==rn || mat.some(row=>!Array.isArray(row)||row.length!==cn||row.some(v=>!Number.isInteger(v)||v < -128||v >127))) throw Error(name+' 행렬의 크기 또는 INT8 범위를 확인하세요.');
    }
    const expected=matrix(c.m,c.n,0);
    for(let r=0;r<c.m;r++)for(let col=0;col<c.n;col++)for(let k=0;k<K;k++)expected[r][col]+=A[r][k]*B[k][col];
    const mem=new Map();
    A.forEach((row,r)=>row.forEach((v,k)=>mem.set(c.baseA+r*K+k,v)));
    B.forEach((row,k)=>row.forEach((v,col)=>mem.set(c.baseB+col*K+k,v)));
    let banksA=matrix(R,K,null),banksB=matrix(C,K,null);
    let edgeA=Array.from({length:R},()=>({data:null,valid:false,k:null}));
    let edgeB=Array.from({length:C},()=>({data:null,valid:false,k:null}));
    let pe=Array.from({length:R},()=>Array.from({length:C},()=>({a:0,b:0,av:false,bv:false,ak:null,bk:null,acc:0})));
    let reqSeq=Object.assign(initSeq(0),{finished:true}),rspSeq=copy(reqSeq);
    let state='IDLE',i0=0,j0=0,t=0,stR=0,stC=0,stAddr=0,stRow=0;
    const result=matrix(c.m,c.n,null),frames=[],queue=[];
    const stats={busyCycles:0,stateCycles:{IDLE:0,SETUP:0,LOAD:0,COMPUTE:0,STORE:0,DONE:0},readStalls:0,writeStalls:0,requests:0,responses:0,writes:0,macs:0,tiles:0,predictedCycles:0};
    let finished=false;
    for(let cycle=0;cycle<50000;cycle++) {
      const rv=Math.min(R,c.m-i0),cv=Math.min(C,c.n-j0),aStart=c.baseA+i0*K,bStart=c.baseB+j0*K,cStart=c.baseC+(i0*c.n+j0)*4;
      const req={valid:state==='LOAD'&&!reqSeq.finished,ready:ready(cycle,c.stall,0),fire:false,addr:reqSeq.addr};req.fire=req.valid&&req.ready;
      const arriving=queue.length&&queue[0].due===cycle?queue.shift():null;
      const rsp={valid:!!arriving,fire:state==='LOAD'&&!!arriving,data:arriving?arriving.data:[],phase_b:rspSeq.phase_b,lane:rspSeq.lane,k:rspSeq.k,cnt:Math.min(c.width,K-rspSeq.k),addr:rspSeq.addr};
      const store={valid:state==='STORE',ready:ready(cycle,c.stall,7919),fire:false,addr:stAddr,data:pe[stR][stC].acc,row:stR,col:stC};store.fire=store.valid&&store.ready;
      const lane=(edges,count,validCount)=>Array.from({length:count},(_,i)=>{const k=t-i,inRange=state==='COMPUTE'&&t>=i&&k<K&&i<validCount;return {lane:i,k,rtlK:k&65535,inRange,addr:inRange?k:0,valid:edges[i].valid,data:edges[i].data,readK:edges[i].k};});
      const lanesA=lane(edgeA,R,rv),lanesB=lane(edgeB,C,cv),events=[];
      let nextState=state,nextT=t,nextI=i0,nextJ=j0,nextStR=stR,nextStC=stC,nextStAddr=stAddr,nextStRow=stRow;
      const frame={cycle,state,nextState,t,i0,j0,rowsValid:rv,colsValid:cv,busy:state!=='IDLE',done:state==='DONE',start:cycle===0,reqSeq:seqView(reqSeq,c),rspSeq:seqView(rspSeq,c),req,rsp,store,lanesA,lanesB,pes:[],events};
      stats.stateCycles[state]++;if(state!=='IDLE')stats.busyCycles++;
      if(req.valid&&!req.ready) {stats.readStalls++;events.push('읽기 ready=0: 요청 주소와 순서 생성기 유지');}
      if(store.valid&&!store.ready) {stats.writeStalls++;events.push('쓰기 ready=0: 주소·데이터·PE 선택 유지');}
      if(req.fire) {queue.push({due:cycle+c.latency,data:Array.from({length:c.width},(_,b)=>mem.get(req.addr+b)||0)});stats.requests++;events.push('메모리 요청 수락 @'+req.addr);}
      // Read-before-write semantics: bank output FF sees old bank contents.
      const nextEdgeA=lanesA.map(l=>({data:banksA[l.lane][l.addr],valid:l.inRange,k:l.inRange?l.k:null}));
      const nextEdgeB=lanesB.map(l=>({data:banksB[l.lane][l.addr],valid:l.inRange,k:l.inRange?l.k:null}));
      const nextPE=pe.map((row,r)=>row.map((old,col)=>{
        const ae=col===0?{data:edgeA[r].data,valid:edgeA[r].valid,k:edgeA[r].k}:{data:pe[r][col-1].a,valid:pe[r][col-1].av,k:pe[r][col-1].ak};
        const be=r===0?{data:edgeB[col].data,valid:edgeB[col].valid,k:edgeB[col].k}:{data:pe[r-1][col].b,valid:pe[r-1][col].bv,k:pe[r-1][col].bk};
        const clear=state==='SETUP',mac=!clear&&ae.valid&&be.valid,product=ae.data===null||be.data===null?null:ae.data*be.data;
        if(mac && ae.k!==be.k)throw Error('Skew mismatch PE('+r+','+col+')');
        if(mac && product===null)throw Error('Uninitialized valid bank byte');
        const after=clear?0:mac?(old.acc+product)|0:old.acc;
        frame.pes.push({row:r,col,a:ae.data,b:be.data,av:ae.valid,bv:be.valid,mac,product,before:old.acc,after,k:mac?ae.k:null,clear});
        if(mac)stats.macs++;
        return clear?{a:0,b:0,av:false,bv:false,ak:null,bk:null,acc:0}:{a:ae.data,b:be.data,av:ae.valid,bv:be.valid,ak:ae.k,bk:be.k,acc:after};
      }));
      if(rsp.fire) {
        const bank=rsp.phase_b?banksB:banksA;
        for(let j=0;j<rsp.cnt;j++)bank[rsp.lane][rsp.k+j]=rsp.data[j];
        stats.responses++;events.push((rsp.phase_b?'B':'A')+' bank '+rsp.lane+' ← k '+rsp.k+'..'+(rsp.k+rsp.cnt-1)+' (mask '+Array.from({length:c.width},(_,j)=>j<rsp.cnt?1:0).reverse().join('')+')');
      }
      if(store.fire) {result[i0+stR][j0+stC]=store.data;stats.writes++;events.push('C['+(i0+stR)+','+(j0+stC)+'] = '+store.data+' 저장 @'+store.addr);}
      if(state==='SETUP') {reqSeq=initSeq(aStart);rspSeq=initSeq(aStart);stats.tiles++;events.push('PE clear + 요청/응답 load_seq init');}
      else {if(req.fire)reqSeq=advance(reqSeq,c,rv,cv,bStart);if(rsp.fire)rspSeq=advance(rspSeq,c,rv,cv,bStart);}
      switch(state) {
        case 'IDLE':if(cycle===0){nextState='SETUP';events.push('start 수락: 명령 latch');}break;
        case 'SETUP':nextState='LOAD';break;
        case 'LOAD':if(frame.rspSeq.finished){nextState='COMPUTE';nextT=0;events.push('응답 finished 관측 → COMPUTE');}break;
        case 'COMPUTE':nextT=t+1;if(t===K+R+C-2){nextState='STORE';nextStR=0;nextStC=0;nextStAddr=cStart;nextStRow=cStart;events.push('마지막 MAC까지 배출 완료 → STORE');}break;
        case 'STORE':if(store.fire){
          if(stR===rv-1&&stC===cv-1){
            if(i0+R>=c.m&&j0+C>=c.n)nextState='DONE';
            else {if(j0+C<c.n)nextJ=j0+C;else{nextJ=0;nextI=i0+R;}nextState='SETUP';}
          }else if(stC===cv-1){nextStC=0;nextStR=stR+1;nextStRow=stRow+c.n*4;nextStAddr=stRow+c.n*4;}
          else {nextStC=stC+1;nextStAddr=stAddr+4;}
        }break;
        case 'DONE':nextState='IDLE';events.push('done=1 (1사이클), 이후 IDLE');break;
      }
      frame.nextState=nextState;frame.reqSeqAfter=seqView(reqSeq,c);frame.rspSeqAfter=seqView(rspSeq,c);
      frame.acc=nextPE.map(row=>row.map(p=>p.acc));frame.banksA=copy(banksA);frame.banksB=copy(banksB);frame.result=copy(result);
      frame.outA=copy(nextEdgeA);frame.outB=copy(nextEdgeB);
      frames.push(frame);
      if(state==='IDLE'&&cycle>0){finished=true;break;}
      state=nextState;t=nextT;i0=nextI;j0=nextJ;stR=nextStR;stC=nextStC;stAddr=nextStAddr;stRow=nextStRow;pe=nextPE;edgeA=nextEdgeA;edgeB=nextEdgeB;
    }
    if(!finished)throw Error('Simulation exceeded 50000 cycles');
    for(let r=0;r<c.m;r+=R)for(let col=0;col<c.n;col+=C){const rv=Math.min(R,c.m-r),cv=Math.min(C,c.n-col);stats.predictedCycles+=1+(rv+cv)*Math.ceil(K/c.width)+c.latency+1+(K+R+C-1)+rv*cv;}
    stats.predictedCycles+=1+stats.readStalls+stats.writeStalls;
    stats.correct=JSON.stringify(result)===JSON.stringify(expected);stats.cyclesMatch=stats.busyCycles===stats.predictedCycles;stats.expectedMacs=c.m*c.n*K;
    if(!stats.correct || !stats.cyclesMatch || stats.macs!==stats.expectedMacs)throw Error('Internal trace validation failed');
    return {config:c,A,B,expected,result,frames,stats};
  }
  const api={makeTrace,presets,normalize};root.GemmSim=api;if(typeof module!=='undefined'&&module.exports)module.exports=api;
})(typeof window!=='undefined'?window:globalThis);
