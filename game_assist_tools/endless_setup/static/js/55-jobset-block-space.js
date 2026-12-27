// 有机界面的多链星图。沿用 Three.js，禁用 WebGL 的 WebView 用同一组空间坐标绘制。
(function () {
'use strict';
if (!jobFrontendIsOrganic()) return;

function symbol(seg) {
  if (!seg) return {k:7};
  if (seg.type === 'plant') return {k:0, img:jobFindPlant(seg.label)?.img};
  if (seg.type === 'action') {
    return {k:seg.action === 'wait' ? 3 : 4, img:jobGenericActionById(seg.action)?.img};
  }
  const act = jobBoardActionOfKey(seg.key);
  return {k:seg.type === 'feed' ? 1 : 2, img:act && jobBoardActionImg(act)};
}

window.jobBlockSpace = function (host, plan, catalog, index, pick, step, onPhase) {
  const sky = document.createElement('div');
  sky.className = 'job-block-sky';
  host.appendChild(sky);
  let scene, timer, stopped = false, tries = 0, following = false;
  function phase(text, active) {
    following = active;
    if (!stopped && onPhase) onPhase(text, active);
  }
  function sync(p, entries, selected, action) {
    if (stopped) return;
    plan = p; catalog = entries; index = selected; step = action;
    if (!scene) return;
    const lookup = new Map(entries.map(a => [a.ref, { ...symbol(a.seg), label:a.label }]));
    // 模型：GPT-6，思考强度：未知。用红色和文字同时标记末波入口。
    const blocks = plan.blocks.map((b, i) => ({ ...b, color:b.enter==='wave' ? 0xf05252 : i % 6,
      actions:b.actions.map(a => ({ ...a, ...(lookup.get(a.ref) || {k:7, label:'动作已删除'}) })) }));
    scene.sync(blocks, index, step);
  }
  function start() {
    if (stopped) return;
    if (!window.OB.loadThree()) {
      if (window.OB._threeFailed || ++tries > 100) {
        sky.textContent = '星图组件无法加载，可切回链条继续编辑。';
        phase('', false);
        return;
      }
      timer = setTimeout(start, 80);
      return;
    }
    scene = makeSpace(sky, window.THREE, pick, phase);
    sync(plan, catalog, index, step);
    if (following) scene.follow(true);
  }
  function dispose() {
    stopped = true; following = false;
    clearTimeout(timer);
    if (scene) scene.destroy();
    scene = null;
    sky.remove();
  }
  dispose.sync = sync;
  dispose.follow = on => {
    if (stopped) return;
    following = !!on;
    if (scene) scene.follow(following);
  };
  dispose.following = () => following;
  start();
  return dispose;
};

function makeSpace(host, THREE, pick, onPhase) {
  const V = (x=0,y=0,z=0) => new THREE.Vector3(x,y,z);
  const clamp = (v,a,b) => Math.max(a,Math.min(b,v));
  const palette = [0x8bdbaf,0xe7b455,0xff947d,0x7fcadd,0xbdaceb,0xced878];
  const colors = [0x8acb7a,0x90d598,0xea9063,0x87b4da,0xe1b47c,0xacf38e,0xb0a0f1,0xffabbd];
  let canvas = document.createElement('canvas'), renderer;
  const tracks=[];
  try {
    renderer=new THREE.WebGLRenderer({canvas,alpha:true,antialias:true});
    canvas.dataset.renderer='webgl';
  } catch (err) {
    // WebGL 初始化可能已占用旧画布的上下文。
    canvas=document.createElement('canvas');
    renderer=makeRaster(canvas);
    canvas.dataset.renderer='canvas2d';
  }
  const camera = new THREE.PerspectiveCamera(42,1,.1,900), scene = new THREE.Scene();
  const group = new THREE.Group();
  const labels = document.createElement('div');
  canvas.tabIndex=0;
  canvas.setAttribute('aria-label','拖动旋转，滚轮或双指缩放，双击复位。方向键可旋转，按 Home 复位。');
  labels.className = 'jb-labels';
  host.append(canvas,labels);
  const sun = new THREE.PointLight(0xffe2a8,60,40), key = new THREE.DirectionalLight(0xbfe6ff,.98);
  sun.position.set(0,0,1);key.position.set(-5,8,10);
  scene.add(group,new THREE.HemisphereLight(0xeaf7d6,0x16241a,1.87),sun,key);
  const pos = new Float32Array(480*3), starGeo = new THREE.BufferGeometry();
  for(let i=0;i<480;i++) pos.set([(Math.random()-.5)*76,(Math.random()-.5)*76,-6-Math.random()*28],i*3);
  starGeo.setAttribute('position',new THREE.BufferAttribute(pos,3));
  scene.add(new THREE.Points(starGeo,new THREE.PointsMaterial({color:0xcfe8a9,size:.102,transparent:true,opacity:.53})));
  const paths=[], hits=[], badges=new Map();
  const flight=[], comet=[];
  // 光点始终沿路线移动。「跟随流程」只决定相机是否追踪它。
  let tracking=false, preview=null, elapsed=0, duration=0, last=0, wake=0, caption='';
  let data=[], signature='',focus=-1,action=-1;
  let width=0,height=0,raf=0,dead=false,drag=null,pinch=0,preferFocus=false;
  const labelView=new THREE.Matrix4();
  let labelsDirty=true;
  const center=V(),size=V(),target=V(),offset=V();
  let radius=0,dist=0,zoom=1,yaw=0,pitch=.1;
  function release(obj) {
    const resources=new Set();
    obj.traverse(m=>{if(m.geometry && !m.isSprite) resources.add(m.geometry);if(m.material) resources.add(m.material);});
    resources.forEach(r=>r.dispose());obj.clear();
  }
  function bead(num,a) {
    const pic=a.img,key=num+'|'+pic;
    if (badges.has(key)) return badges.get(key);
    const c=document.createElement('canvas'); c.width=c.height=96;
    const ctx=c.getContext('2d');
    ctx.textAlign='center';ctx.textBaseline='middle';
    ctx.font='bold '+(num<10?64:num<100?54:38)+'px Arial,sans-serif';
    ctx.fillStyle='#102018';ctx.fillText(String(num),48,52,92);
    const map=new THREE.CanvasTexture(c);map.colorSpace=THREE.SRGBColorSpace;
    if(pic){
      const im=new Image();
      im.onload=()=>{
        if(dead)return;
        const scale=Math.min(68/im.width,68/im.height);
        ctx.clearRect(0,0,96,96);
        ctx.save();
        ctx.drawImage(im,49-im.width*scale/2,51-im.height*scale/2,im.width*scale,im.height*scale);
        ctx.restore();
        ctx.fillStyle='#eef9cd';ctx.beginPath();ctx.arc(17,15,14,0,7);ctx.fill();
        ctx.font='bold 20px Arial';ctx.fillStyle='#152d21';ctx.fillText(String(num),17,16,24);
        map.needsUpdate=true;request()
      };
      im.src=pic;
    }
    badges.set(key,map);return map;
  }
  function solid(geometry,color,emissive,at,bi) {
    const mat=new THREE.MeshStandardMaterial({color,emissive,roughness:.6,flatShading:true});
    const m=new THREE.Mesh(geometry,mat);
    m.position.copy(at);group.add(m);
    m.userData={bi,ai:-1};hits.push(m);return m;
  }
  const TAU=Math.PI*2;
  function ring(at,tilt=.52,r=3.3,angle=0) {
    const loop=new THREE.Curve();
    loop.getPoint=(u,v=V())=>{
      const a=TAU*u+angle,cy=Math.cos(a)*r;
      return v.set(Math.sin(a)*r,cy*Math.cos(tilt),-cy*Math.sin(tilt)).add(at);
    };
    return loop;
  }
  function arc(a,b,c,d){return new THREE.CubicBezierCurve3(a,b,c,d);}
  function layout() {
    const n=data.length;
    if (n===3 && !data[0].loop && data[1].loop && !data[2].loop) {
      // 原有机界面中的进场、恒星轨道和离场曲线。
      const r=ring(V()),top=r.getPoint(0),side=r.getPoint(.25);
      return [
        {curve:arc(V(-6.4,6.6),V(-6.4,3.4),V(-3.4,top.y+.1,top.z),top),anchor:V(-6.4,6.6)},
        {curve:r,core:V(),anchor:r.getPoint(.75),exit:.25},
        {curve:arc(side,V(3.3,-3.4),V(6.4,-3.6),V(6.4,-6.6)),anchor:V(6.4,-6.6)}
      ];
    }
    // 在纵深交错的折返路径上串接曲线和闭环。入口与出口取自对应轨道上的真实点。
    const cols=n===1?1:Math.ceil(Math.sqrt(n)),rows=Math.ceil(n/cols);
    const points=data.map((b,i)=>{
      const row=Math.floor(i/cols),col=(row%2?cols-1-i%cols:i%cols);
      return V((col-(cols-1)/2)*9.2,((rows-1)/2-row)*8.4-col*1.4+(cols-1)*.7,Math.sin(i*1.47)*1.8);
    });
    const plans=data.map((b,i)=>{
      const p=points[i],prev=points[i-1]||p.clone().add(V(-4,3)),next=points[i+1]||p.clone().add(V(Math.floor(i/cols)%2?-4:4,-3));
      const left=prev.clone().sub(p).normalize(),right=next.clone().sub(p).normalize();
      if(b.loop) {
        const tilt=.52+.19*Math.sin(i*2.4),ang=v=>Math.atan2(v.x,v.y/Math.cos(tilt));
        const r=ring(p,tilt,3.28,ang(left)),exit=(ang(right)-ang(left))/TAU;
        return {core:p,curve:r,from:r.getPoint(0),to:r.getPoint(exit),exit:(exit+1)%1,anchor:p.clone().add(V(0,3.1))};
      }
      const a=p.clone().addScaledVector(left,3.48),d=p.clone().addScaledVector(right,3.48);
      const lift=V(.2,1.45,1.6);
      return {curve:arc(a,p.clone().add(lift),p.clone().sub(lift),d),from:a,to:d,anchor:p.clone().add(V(0,1.25))};
    });
    return plans;
  }
  const up=V(0,1,0);
  function tube(curve,mat,closed,link) {
    const track=new THREE.Mesh(new THREE.TubeGeometry(curve,link?30:100,link ? .029:.042,7,closed),mat);
    group.add(track);
    const turns=closed?[.25,.75]:[link ? .5:.89];
    if(canvas.dataset.renderer==='canvas2d') tracks.push({
      mat,link,points:curve.getPoints(link?28:110),
      arrows:turns.map(u=>[curve.getPointAt(u),curve.getPointAt(u+.01)])
    });
    for(const u of turns){
      const tip=new THREE.Mesh(new THREE.ConeGeometry(.165,.46,10),mat);
      curve.getPointAt(u,tip.position);
      tip.quaternion.setFromUnitVectors(up,curve.getTangentAt(u).normalize());
      group.add(tip);
    }
  }
  function label(b,i,color) {
    const tag=document.createElement('button');
    tag.type='button';tag.setAttribute('aria-label',b.name);
    // 模型：GPT-6，思考强度：未知
    tag.textContent=(b.enabled===false?'Ⅱ ':b.loop?'↻ ':String(i+1).padStart(2,'0')+' ')+(b.enter==='wave'?'末波 · ':'')+b.name;
    tag.onclick=()=>select(i,-1);
    labels.appendChild(tag);return tag;
  }
  function build(){
    labelsDirty=true;
    release(group); hits.length=0; paths.length=0; tracks.length=0;labels.replaceChildren();
    const plan=layout(),box=new THREE.Box3();
    data.forEach((b,i)=>{
      const q=plan[i],curve=q.curve,off=b.enabled===false;
      const color=off?0x809488:(palette[b.color]??b.color??0x8bdbaf);
      const mat=new THREE.MeshBasicMaterial({color,transparent:true,opacity:.52});
      const css='#'+mat.color.getHexString(),tag=label(b,i,css);
      const path={...q,mat,tag,css,off,nodes:[]};
      paths.push(path);
      tube(curve,mat,b.loop,false);
      const last=plan[i-1];
      if(last && last.to && q.from){
        const m=last.to.clone().lerp(q.from,.5);
        path.link=arc(last.to,m.clone().add(V(0,0,.55)),m.clone().add(V(0,0,.72)),q.from);
        tube(path.link,mat,false,true);
      }
      curve.getPoints(36).forEach(p=>box.expandByPoint(p));
      if(q.core){
        path.star=solid(new THREE.IcosahedronGeometry(1.15,2),off?color:0xb6d27c,off?0x111917:0x3f5e24,q.core,i);
        const shell = new THREE.IcosahedronGeometry(1.65,1);
        const cage=new THREE.LineSegments(new THREE.WireframeGeometry(shell),new THREE.LineBasicMaterial({color:0xcfe8a9,transparent:true,opacity:.21}));
        shell.dispose();cage.position.copy(q.core);cage.rotation.y=.43;group.add(cage);path.cage=cage;
      }
      if(i===0)solid(new THREE.OctahedronGeometry(.52),off?color:0xe0b45a,0x6a4a14,q.from||curve.getPoint(0),i);
      if(i===data.length-1)solid(new THREE.DodecahedronGeometry(.56),off?color:0xe08a6a,0x6a2e1c,q.to||curve.getPoint(1),i);
      const n=b.actions.length,scale=clamp(curve.getLength()*(b.loop?1:.72)/Math.max(1,n)/1.45,.22,1.16);
      b.actions.forEach((a,j)=>{
        const u=b.loop?(j+.5)/n:.125+.75*(j+.5)/n;
        const beadGroup=new THREE.Group();
        curve.getPointAt(u,beadGroup.position);
        const tint=off?0x77847e:colors[a.k]||color;
        const ball=new THREE.Mesh(new THREE.SphereGeometry(.49,22,16),new THREE.MeshStandardMaterial({color:tint,roughness:.47,emissive:tint,emissiveIntensity:.27}));
        ball.userData={bi:i,ai:j};hits.push(ball);
        const halo=new THREE.Mesh(new THREE.TorusGeometry(.67,.046,8,48),new THREE.MeshBasicMaterial({color:0xfff3be,depthTest:false,transparent:true}));
        const number=new THREE.Sprite(new THREE.SpriteMaterial({map:bead(j+1,a),transparent:true,depthWrite:false,depthTest:false}));
        const s=a.img?1.35:.96;
        number.scale.set(s,s,1);number.renderOrder=4;
        beadGroup.add(ball,halo,number);group.add(beadGroup);
        path.nodes.push({beadGroup,ball,halo,number,u,scale});
      });
    });
    box.getCenter(center);box.getSize(size);
  }
  // 与 WebGL 共用曲线、场景坐标、相机、射线拾取和标签定位。只替换最后的绘制步骤。
  function makeRaster(view) {
    const ctx=view.getContext('2d');
    if(!ctx)throw new Error('当前浏览器无法创建绘图画布');
    let dpr=1;
    const line=(from,to)=>{
      ctx.beginPath();ctx.moveTo(from[0],from[1]);ctx.lineTo(to[0],to[1]);ctx.stroke();
    };
    const dot=(x,y,r,fill)=>{
      ctx.beginPath();ctx.arc(x,y,r,0,TAU);ctx.fillStyle=fill;ctx.fill();
    };
    function projectScale(v){
      const depth=-v.clone().applyMatrix4(camera.matrixWorldInverse).z;
      return depth>.1?height/(2*Math.tan(camera.fov*Math.PI/360)*depth):0;
    }
    function track({points,mat,link,arrows}){
      ctx.strokeStyle=ctx.fillStyle='#'+mat.color.getHexString();
      ctx.globalAlpha=mat.opacity;ctx.lineWidth=link?1:1.65;
      ctx.beginPath();
      let start=true;
      for(const point of points){
        const [x,y,z]=screen(point);
        if(Math.abs(z)>1){start=true;continue;}
        if(start)ctx.moveTo(x,y);else ctx.lineTo(x,y);
        start=false;
      }
      ctx.stroke();
      for(const [a,b] of arrows){
        const [x,y,z]=screen(a),[tx,ty]=screen(b);
        if(Math.abs(z)>1)continue;
        const k=clamp(projectScale(a)*.18,2,6);
        ctx.save();ctx.translate(x,y);ctx.rotate(Math.atan2(ty-y,tx-x));
        ctx.beginPath();ctx.moveTo(1.4*k,0);ctx.lineTo(-k,-.86*k);ctx.lineTo(-k,.86*k);
        ctx.closePath();ctx.fill();ctx.restore();
      }
      ctx.globalAlpha=1;
    }
    function sphere(m) {
      // 凸多面体只需绘制朝向相机的三角面，复用原几何体的顶点。
      const attr=m.geometry.attributes.position;
      const vector=V(),color=m.material.color.clone(),sunDir=V(-.4,.65,1).normalize();
      const abc=[V(),V(),V()],normal=V();
      for(let j=0;j<attr.count;j+=3){
        for(let k=0;k<3;k++)abc[k].fromBufferAttribute(attr,j+k).applyQuaternion(m.quaternion).multiply(m.scale);
        const [a,b,c]=abc;
        normal.subVectors(b,a).cross(vector.subVectors(c,a)).normalize();
        if(normal.dot(vector.copy(camera.position).sub(m.position).sub(a))<=0)continue;
        const intensity=.38+Math.max(0,normal.dot(sunDir))*.78;
        color.copy(m.material.color).multiplyScalar(intensity);
        const f=screen(a.add(m.position)),g=screen(b.add(m.position)),h=screen(c.add(m.position));
        ctx.beginPath();ctx.moveTo(f[0],f[1]);ctx.lineTo(g[0],g[1]);ctx.lineTo(h[0],h[1]);
        ctx.closePath();ctx.strokeStyle=ctx.fillStyle='#'+color.getHexString();
        ctx.lineWidth=.7;ctx.fill();ctx.stroke();
      }
    }
    function paint(){
      scene.updateMatrixWorld(true);
      ctx.setTransform(dpr,0,0,dpr,0,0);
      ctx.clearRect(0,0,width,height);ctx.lineCap='round';ctx.lineJoin='round';
      const point=V();
      for(let j=0;j<pos.length;j+=3){
        const [x,y,z]=screen(point.fromArray(pos,j));
        if(Math.abs(z)>1||x<0||x>width||y<0||y>height)continue;
        dot(x,y,(j%7)*.07+.5,'#cfe8a967');
      }
      tracks.forEach(track);
      for(const mesh of group.children){
        if(mesh.isLineSegments){
          const attr=mesh.geometry.attributes.position;
          ctx.strokeStyle='#cfe8a930';ctx.lineWidth=.68;
          for(let k=0;k<attr.count;k+=2){
            const at=i=>screen(point.fromBufferAttribute(attr,i).applyMatrix4(mesh.matrixWorld));
            line(at(k),at(k+1));
          }
        }else if(mesh.isMesh&&mesh.userData.ai===-1&&Math.abs(screen(mesh.position)[2])<=1)sphere(mesh);
      }
      const queue=[];
      paths.forEach(p=>p.nodes.forEach((n,j)=>{
        const pt=n.beadGroup.position,[x,y,z]=screen(pt);
        if(Math.abs(z)>1)return;
        queue.push({n,x,y,z,r:Math.max(.8,.49*n.beadGroup.scale.x*projectScale(pt)),j});
      }));
      queue.sort((a,b)=>b.z-a.z);
      for(const {n,x,y,r,j} of queue){
        const col=n.ball.material.color;
        const light=ctx.createRadialGradient(x-r*.36,y-r*.4,0,x,y,r);
        light.addColorStop(0,'#'+col.clone().lerp(new THREE.Color(0xffffff),.47).getHexString());
        light.addColorStop(.63,'#'+col.getHexString());
        light.addColorStop(1,'#'+col.clone().multiplyScalar(.42).getHexString());
        dot(x,y,r,light);
        if(n.halo.visible){
          ctx.strokeStyle='#fff3be';ctx.lineWidth=2;
          ctx.beginPath();ctx.arc(x,y,r+3,0,TAU);ctx.stroke();
        }
        if(n.number.visible){
          ctx.fillStyle='#102018';ctx.font='bold '+Math.max(7,1.22*r)+'px Arial,sans-serif';
          const img=n.number.material.map.image;
          const d=r*n.number.scale.x/.49;
          ctx.drawImage(img,x-d/2,y-d/2,d,d);
        }
      }
      for(const m of comet) if(m.visible){
        const [x,y,z]=screen(m.position);
        if(Math.abs(z)>1)continue;
        ctx.globalAlpha=m.material.opacity;
        dot(x,y,Math.max(1,.16*m.scale.x*projectScale(m.position)),'#fff6bf');
      }
      ctx.globalAlpha=1;
    }
    return {
      setPixelRatio(v){dpr=v;},
      setSize(w,h){view.width=Math.round(w*dpr);view.height=Math.round(h*dpr);},
      render:paint,
      dispose(){view.width=view.height=0;}
    };
  }
  // 结构演示沿用原星图的节奏，循环最多示意两圈，不用实际作业时长驱动画面。
  function clearPreview(){
    preview=null; caption='';
    comet.forEach(m=>m.visible=false);
  }
  function route(){
    // 编辑时保留同一板块、同一圈的进度，即使前面插入或移除了其他板块。
    const old=flight.find(f=>elapsed>=f.start && elapsed<f.end);
    const progress=old ? (elapsed-old.start)/(old.end-old.start) : 0;
    flight.length=0; duration=elapsed=0; clearPreview();
    function leg(i,curve,seconds,lap=0,until=1){
      if(seconds<=0)return;
      const id=data[i].id,link=curve===paths[i].link;
      if(old && old.id===id && old.lap===lap && old.link===link)elapsed=duration+progress*seconds;
      flight.push({id,i,curve,start:duration,end:duration+seconds,lap,until,link});
      duration+=seconds;
    }
    let prev=-1;
    data.forEach((b,i)=>{
      const counted=b.loop && (b.rule==='count'||b.rule==='any');
      if(b.enabled===false || (counted && b.count===0))return;
      const p=paths[i],q=paths[prev];
      if(q && q.exit)leg(prev,q.curve,2.4*q.exit,0,q.exit);
      if(prev===i-1 && p.link)leg(i,p.link,.5);
      const laps=b.loop ? (counted && b.count===1?1:2):1;
      for(let n=1;n<=laps;n++)leg(i,p.curve,b.loop?2.4:2,n);
      prev=i;
    });
    if(!flight.length){
      tracking=false;onPhase('没有启用的链条',false);
    }else if(!comet.length){
      const geo=new THREE.SphereGeometry(.16,12,8);
      for(let i=0;i<10;i++){
        const m=new THREE.Mesh(geo,new THREE.MeshBasicMaterial({color:0xfff6bf,transparent:true,
          opacity:1-i*.095,depthTest:false,depthWrite:false}));
        m.visible=false;m.renderOrder=6;m.scale.setScalar(1-i*.07);
        comet.push(m);scene.add(m);
      }
    }
  }
  function follow(on){
    if(dead)return;
    if(on && !flight.length){onPhase('没有启用的链条',false);return;}
    if(tracking===on)return;
    tracking=on;
    clearTimeout(wake);
    onPhase(caption,on);
    request();
  }
  function advance(now,calm){
    const dt=last?clamp((now-last)/1000,0,calm ? .75 : .075):0;
    last=now;elapsed=(elapsed+dt)%(duration+.7);
    // 在同一条曲线上取样，掉帧时限速，恢复前台后不追赶后台时间。
    let head=null,u=0;
    comet.forEach((m,i)=>{
      const t=elapsed-i*.028;
      const part=flight.find(f=>t>=f.start&&t<f.end);
      m.visible=!!part&&!calm;
      if(!part)return;
      const v=(t-part.start)/(part.end-part.start)*part.until;
      if(!i){head=part;u=v;}
      if(m.visible)part.curve.getPointAt(v,m.position);
    });
    let text='一轮结束';
    preview=null;
    if(head){
      const b=data[head.i],nodes=paths[head.i].nodes;
      let j=head.lap?nodes.findIndex(n=>Math.abs(n.u-u)<.5/nodes.length*(b.loop?1:.75)):-1;
      const a=b.actions[j];
      if(b.loop && a && ((a.freq==='first'&&head.lap>1)||(a.freq==='every'&&head.lap%a.every)))j=-1;
      preview={i:head.i,j};
      text=b.name+(b.loop&&head.lap?' · 第 '+head.lap+' 圈':'')+(j<0?'':' · '+(j+1)+' '+b.actions[j].label);
      if(tracking&&!calm)target.lerp(comet[0].position,1-Math.exp(-5*dt));
    }
    if(text!==caption){caption=text;onPhase(text,tracking);}
    return dt;
  }
  function select(i,j){
    follow(false);preferFocus=j>=0||data.length>7;
    focus=i;action=j;pick(i,j);request();
  }
  function sync(blocks,focusIndex,focusActionIndex=-1){
    if(dead)return;
    const key=JSON.stringify(blocks.map(b=>[b.id,b.name,b.color,b.loop,b.enabled,b.rule,b.count,b.actions.map(a=>[a.k,a.img])]));
    data=blocks;
    const changed=key!==signature;
    if(changed){signature=key;build();route();}
    if(focus!==focusIndex || action!==focusActionIndex){
      if(!changed)follow(false);
      preferFocus=focusActionIndex>=0 || blocks.length>7;
    }
    focus=focusIndex;action=focusActionIndex;
    request();
  }
  function reset(){follow(false);zoom=1;yaw=0;pitch=.1;preferFocus=false;request();}
  function request(){if(!dead&&!raf)raf=requestAnimationFrame(draw);}
  function screen(v){
    const q=v.clone().project(camera);
    return [(q.x+1)*width/2,(1-q.y)*height/2,q.z];
  }
  function placeTags(){
    const obstacles=[];
    for(const h of hits){
      if(h.userData.ai!==-1)continue;
      const [x,y]=screen(h.position);
      const r=h.geometry.type==='IcosahedronGeometry'?height*1.45/(dist*.77):13;
      obstacles.push([x-r,y-r,x+r,y+r]);
    }
    paths.forEach(p=>p.nodes.forEach(n=>{
      const [x,y]=screen(n.beadGroup.position);
      obstacles.push([x-12,y-12,x+12,y+12]);
    }));
    paths.slice().sort((a,b)=>Number(b.hot)-Number(a.hot)).forEach(p=>{
      const el=p.tag,[x,y,z]=screen(p.anchor),w=el.offsetWidth,h=el.offsetHeight;
      if(Math.abs(z)>1||x< -55||x>width+55||y< -55||y>height+55){el.style.visibility='hidden';return;}
      const shift=y>height*.65?1:-1;
      const spots=[[0,shift*31],[-w/2-20,0],[w/2+20,0],[0,-shift*31],[-w/2,shift*35],[w/2,shift*35],[0,shift*56]];
      let best,score=Infinity;
      for(const [dx,dy] of spots){
        const l=clamp(x+dx-w/2,5,width-5-w),t=clamp(y+dy-h/2,6,height-6-h);
        let cost=Math.abs(dx)*.02+Math.abs(dy)*.018;
        for(const [a,b,c,d] of obstacles)cost+=Math.max(0,Math.min(c,l+w)-Math.max(a,l))*Math.max(0,Math.min(d,t+h)-Math.max(b,t));
        if(cost<score){score=cost;best=[l,t,l+w,t+h];}
      }
      if(score>130&&!p.hot){el.style.visibility='hidden';return;}
      el.style.visibility='visible';
      el.style.transform='translate('+Math.round(best[0])+'px,'+Math.round(best[1])+'px)';
      obstacles.push([best[0]-6,best[1]-6,best[2]+6,best[3]+6]);
    });
  }
  function draw(now){
    raf=0;if(dead||!width||!height)return;
    const calm=!!window.OB.reduced?.();
    const animate=flight.length>0 && (!calm || tracking);
    const dt=animate?advance(now,calm):0;
    if(!animate){
      last=0;
      if(preview || caption)clearPreview();
      if(flight.length)onPhase('共 '+data.length+' 条链',false);
    }
    if(dead)return;
    const chasing=tracking && preview && !calm;
    const active=tracking && preview?preview.i:focus,step=tracking && preview?preview.j:action;
    const f=paths[active],selection=f&&f.nodes[step];
    const fit=Math.max(5.4,size.y*.5+1.75,(size.x*.5+1.65)/camera.aspect);
    const close=Math.min(fit,Math.max(4.85,5.25/camera.aspect));
    if(chasing){
      if(!radius)radius=fit;
      radius+=(close-radius)*(1-Math.exp(-4*dt));
    }else if(preferFocus && f){
      target.copy(selection?selection.beadGroup.position:f.core||f.curve.getPointAt(.5));
      radius=close;
    }else{target.copy(center);radius=fit;}
    dist=(radius/Math.tan(camera.fov*Math.PI/360)+size.z*.48)*zoom;
    const cp=Math.cos(pitch),angle=yaw+(chasing?clamp(target.x*.05,-.35,.35):0);
    offset.set(Math.sin(angle)*cp,Math.sin(pitch),Math.cos(angle)*cp);
    camera.position.copy(target).addScaledVector(offset,dist);camera.lookAt(target);
    camera.updateMatrixWorld();
    if(!calm)for(const mesh of hits){
      if(mesh.userData.ai===-1)mesh.rotation.y+=dt*(mesh.geometry.type==='IcosahedronGeometry' ? .16 : .6);
    }
    paths.forEach((p,i)=>{
      const hot=i===active,tag=p.tag,running=preview?.i===i;
      if(p.star && !calm){
        p.cage.rotation.x+=dt*.07;
        p.star.scale.setScalar(1+Math.sin(elapsed*1.5)*.025+(running ? .06 : 0));
      }
      const opacity=p.off ? .19 : running ? .98 : hot ? .82 : .49;
      p.mat.opacity+=(opacity-p.mat.opacity)*(dt && !calm ? 1-Math.exp(-7*dt) : 1);
      if(p.hot!==hot){
        labelsDirty=true;
        p.hot=hot;
        tag.style.background=hot?p.css:'#0e211ceb'; tag.style.color=hot?'#0c2018':p.css;
        tag.style.borderColor=hot?p.css:p.css+'66';
        tag.setAttribute('aria-pressed',String(hot));
      }
      p.nodes.forEach((node,j)=>{
        const sel=(hot&&j===step)||(running&&preview.j===j);
        node.beadGroup.scale.setScalar(node.scale*(sel?1.24:1));
        node.halo.visible=sel;node.halo.quaternion.copy(camera.quaternion);
        node.number.visible=node.scale*height/(camera.position.distanceTo(node.beadGroup.position)*.77)>11 || sel;
      });
    });
    renderer.render(scene,camera);
    // 光点和星体持续运动，静止的镜头下不必逐帧测量、重排全部标签。
    if(labelsDirty || !labelView.equals(camera.matrixWorld)){
      placeTags();
      labelView.copy(camera.matrixWorld);
      labelsDirty=false;
    }
    if(animate){
      clearTimeout(wake);
      if(calm)wake=setTimeout(request,650);
      else request();
    }
  }
  const fingers=new Map(),ray=new THREE.Raycaster(),mouse=new THREE.Vector2();
  const span=()=>{const [a,b]=fingers.values();return Math.hypot(a.x-b.x,a.y-b.y);};
  function pressed(e){
    if(e.button!==0)return;
    follow(false);
    canvas.setPointerCapture(e.pointerId);
    fingers.set(e.pointerId,{x:e.clientX,y:e.clientY});
    if(fingers.size===1){drag={x:e.clientX,y:e.clientY,yaw,pitch,moved:false};canvas.style.cursor='grabbing';}
    else {drag.moved=true;pinch=span();}
  }
  function moved(e){
    if(!drag||!fingers.has(e.pointerId))return;
    fingers.set(e.pointerId,{x:e.clientX,y:e.clientY});
    if(fingers.size>1){
      const d=span();if(pinch&&d)zoom=clamp(zoom*pinch/d,.32,2);pinch=d;request();return;
    }
    const x=e.clientX-drag.x,y=e.clientY-drag.y;
    if(!drag.moved&&Math.hypot(x,y)<5)return;
    drag.moved=true;
    yaw=drag.yaw-x*.008;pitch=clamp(drag.pitch+y*.006,-1.3,1.3);request();
  }
  function released(e){
    if(!fingers.delete(e.pointerId))return;
    if(fingers.size){const [pt]=fingers.values();drag={...pt,yaw,pitch,moved:true};return;}
    const shouldPick=drag&&!drag.moved&&e.type==='pointerup';
    drag=null;pinch=0;canvas.style.cursor='grab';
    if(!shouldPick)return;
    const r=canvas.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top;
    mouse.set(2*x/r.width-1,1-2*y/r.height);
    ray.setFromCamera(mouse,camera);
    const hit=ray.intersectObjects(hits,false)[0];
    if(hit){const {bi,ai}=hit.object.userData;select(bi,ai);return;}
    // 手机上的点选容差，优先命中最近的动作。
    let closest=null,delta=e.pointerType==='touch'?20:10;
    paths.forEach((p,i)=>p.nodes.forEach((n,j)=>{
      const [px,py,pz]=screen(n.beadGroup.position);
      const d=Math.hypot(x-px,y-py);
      if(Math.abs(pz)<1&&d<delta){delta=d;closest=[i,j];}
    }));
    if(closest)select(...closest);
  }
  function resize(){
    labelsDirty=true;
    width=host.clientWidth;height=host.clientHeight;if(dead||!width||!height)return;
    renderer.setPixelRatio(Math.min(devicePixelRatio||1,width<380?1.5:2));
    renderer.setSize(width,height,false);camera.aspect=width/height;camera.updateProjectionMatrix();
    request();
  }
  canvas.addEventListener('pointerdown',pressed);
  canvas.addEventListener('pointermove',moved);
  ['pointerup','pointercancel','lostpointercapture'].forEach(t=>canvas.addEventListener(t,released));
  canvas.addEventListener('wheel',e=>{e.preventDefault();follow(false);zoom=clamp(zoom*Math.exp(Math.sign(e.deltaY)*.1),.32,2);request();},{passive:false});
  canvas.addEventListener('dblclick',reset);
  canvas.addEventListener('keydown',e=>{
    if(e.key==='Home')reset();
    else if(e.key==='ArrowUp'||e.key==='ArrowDown')pitch=clamp(pitch+(e.key==='ArrowUp' ? .12:-.12),-1.3,1.3);
    else if(e.key==='ArrowLeft'||e.key==='ArrowRight')yaw+=e.key==='ArrowLeft' ? .13:-.13;
    else if(['+','=','-'].includes(e.key))zoom=clamp(zoom*(e.key==='-'?1.12:.89),.32,2);
    else return;
    e.preventDefault();follow(false);request();
  });
  const observer=new ResizeObserver(resize);observer.observe(host);resize();
  function destroy(){
    if(dead)return;
    dead=true;observer.disconnect();clearTimeout(wake);cancelAnimationFrame(raf);release(scene);
    badges.forEach(tex=>tex.dispose());badges.clear();renderer.dispose();
    if (renderer.forceContextLoss) renderer.forceContextLoss();
    canvas.remove();labels.remove();paths.length=hits.length=tracks.length=flight.length=comet.length=0;fingers.clear();
  }
  return {sync,follow,destroy};
}
})();
