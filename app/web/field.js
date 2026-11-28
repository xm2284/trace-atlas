// Reparameterize the centerline by arc length before sampling its family
// of ruled surfaces. A progress fraction occupies that fraction of the orbit.
(() => {
  const canvas = document.getElementById("orb");
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const TAU = 2 * Math.PI;
  const STEPS = 152, THREADS = 29, LEVELS = 5;
  const bands = [
    {id:"sherlock", name:"Sherlock", rgb:[252,156,103], tilt:1.00, roll:-.58, phase:.29, start:2.18, lift:-.035},
    {id:"aliens", name:"Aliens Eye", rgb:[133,216,186], tilt:1.10, roll:.58, phase:2.16, start:5.30, lift:.04},
    {id:"maigret", name:"Maigret", rgb:[182,163,237], tilt:.87, roll:-1.19, phase:4.76, start:.52, lift:0}
  ];
  const rgba = (color,alpha) => "rgba(" + color.join(",") + "," + alpha + ")";
  const clamp = (value,lo,hi) => Math.min(hi,Math.max(lo,value));
  function ribbonPoint(band,fraction,fibre) {
    const a = fraction * TAU + band.start;
    const phase = band.phase, q = fibre;
    // The flared edges and torsion keep the silk-like ruled surfaces legible
    // where the three closed orbits cross.
    const angle = a + .075*q*Math.sin(2*a+phase);
    const radius = 1 + .132*Math.cos(2*a+phase) + .026*Math.sin(5*a-phase)
      + q*(.145 + .045*Math.cos(a-phase));
    const x = 1.08*radius*Math.cos(angle);
    const y = .84*radius*Math.sin(angle);
    const z = .225*Math.sin(2*a+phase) + .072*Math.cos(3*a-phase)
      + q*(.19*Math.sin(a+phase)+.115) + q*q*.045*Math.cos(2*a+phase);
    const yy = y*Math.cos(band.tilt) - z*Math.sin(band.tilt);
    const zz = y*Math.sin(band.tilt) + z*Math.cos(band.tilt);
    return [
      x*Math.cos(band.roll) - yy*Math.sin(band.roll),
      x*Math.sin(band.roll) + yy*Math.cos(band.roll) + band.lift,
      zz
    ];
  }
  function uniformOrbit(band) {
    const samples=STEPS*6, lengths=[0], params=[];
    let last=ribbonPoint(band,0,0);
    for(let i=1;i<=samples;i++) {
      const next=ribbonPoint(band,i/samples,0);
      lengths.push(lengths[i-1]+Math.hypot(next[0]-last[0],next[1]-last[1],next[2]-last[2]));
      last=next;
    }
    let seg=1;
    for(let i=0;i<=STEPS;i++) {
      const distance=lengths[samples]*i/STEPS;
      while(seg<samples && lengths[seg]<distance) seg++;
      const relative=(distance-lengths[seg-1])/(lengths[seg]-lengths[seg-1]);
      params.push((seg-1+relative)/samples);
    }
    return params;
  }
  const strands = bands.map(band => {
    const params=uniformOrbit(band);
    return Array.from({length:THREADS},(_,k) => {
      const values = new Float32Array((STEPS+1)*3);
      const fibre = 2*k/(THREADS-1)-1;
      for (let i=0; i<=STEPS; i++) values.set(ribbonPoint(band,params[i],fibre),3*i);
      return values;
    });
  });
  const neutral = [166,182,171];
  const coreDust = Array.from({length:560},(_,i) => {
    const y = (i+.5)/560 * 2-1, radius = Math.sqrt(1-y*y), a = i * 2.39996323;
    return [radius*Math.cos(a)*.39,y*.39,radius*Math.sin(a)*.39];
  });
  let width=0,height=0,ratio=1,centerX=0,centerY=0,scaleX=0,scaleY=0;
  let yaw=-.17,pitch=.12,phase=0,frame=0,dirty=true,visible=true,lastFrame=0,lastMotion=0;
  let drag=null, hovered="", hitPaths=[], lastEndpoints=[];
  const camera={cy:1,sy:0,cp:1,sp:0};
  const reduced = () => scene.motion.matches;
  function resize() {
    const rect = canvas.getBoundingClientRect();
    width=rect.width; height=rect.height;
    if (!width || !height) return;
    ratio=Math.min(window.devicePixelRatio || 1,2);
    canvas.width=Math.round(width*ratio);
    canvas.height=Math.round(height*ratio);
    centerX=width*.51; centerY=height*.495;
    const unit=Math.min(width/2.93,height/2.52);
    scaleY=unit;
    scaleX=unit*clamp(width/height*.82,.98,1.42);
    requestDraw();
  }
  function project(x,y,z,out) {
    const xx=camera.cy*x+camera.sy*z;
    const zz=-camera.sy*x+camera.cy*z;
    const yy=camera.cp*y-camera.sp*zz;
    const depth=camera.sp*y+camera.cp*zz;
    const perspective=1+.096*depth;
    out[0]=centerX+xx*scaleX*perspective;
    out[1]=centerY+yy*scaleY*perspective;
    out[2]=depth;
  }
  function cross(x,y,r) {
    ctx.moveTo(x-r,y);ctx.lineTo(x+r,y);ctx.moveTo(x,y-r);ctx.lineTo(x,y+r);
  }
  function guides() {
    const rx=Math.min(width*.456,scaleX*1.66), ry=Math.min(height*.43,scaleY*1.05);
    ctx.lineWidth=.55;
    ctx.strokeStyle="rgba(188,201,183,.20)";
    ctx.beginPath();ctx.ellipse(centerX,centerY,rx,ry,-.11,0,TAU);ctx.stroke();
    ctx.strokeStyle="rgba(185,199,180,.15)";
    ctx.setLineDash([1.5,4.5]);
    ctx.beginPath();ctx.ellipse(centerX,centerY,rx*.92,ry*.92,-.11,0,TAU);ctx.stroke();
    ctx.setLineDash([]);
    ctx.beginPath();
    const angle=-.11, cc=Math.cos(angle), ss=Math.sin(angle);
    for (let i=0;i<64;i++) {
      const a=TAU*i/64, x=Math.cos(a)*rx,y=Math.sin(a)*ry;
      const xx=centerX+x*cc-y*ss, yy=centerY+x*ss+y*cc;
      const n=i%8===0?4:1.7;
      ctx.moveTo(xx,yy);ctx.lineTo(xx+(xx-centerX)*n/rx,yy+(yy-centerY)*n/ry);
    }
    ctx.strokeStyle="rgba(198,210,191,.36)";ctx.stroke();
    ctx.beginPath();
    cross(centerX-rx*.93,centerY-ry*.58,2.4);
    cross(centerX+rx*.93,centerY+ry*.58,2.4);
    ctx.strokeStyle="rgba(199,206,188,.5)";ctx.stroke();
  }
  function nucleus() {
    const radius=scaleY*.44;
    const gradient=ctx.createRadialGradient(centerX-radius*.22,centerY-radius*.27,0,centerX,centerY,radius);
    gradient.addColorStop(0,"rgba(83,100,92,.43)");
    gradient.addColorStop(.58,"rgba(38,54,52,.73)");
    gradient.addColorStop(.87,"rgba(25,37,38,.56)");
    gradient.addColorStop(1,"rgba(26,39,40,0)");
    ctx.fillStyle=gradient;
    ctx.beginPath();ctx.arc(centerX,centerY,radius,0,TAU);ctx.fill();
    const out=[0,0,0];
    const clouds=[new Path2D(),new Path2D(),new Path2D(),new Path2D()];
    for (const [x,y,z] of coreDust) {
      project(x,y,z,out);
      if(out[2]<-.11) continue;
      const level=clamp(Math.floor((out[2]+.11)*7.9),0,3);
      const r=(.37+level*.1)*clamp(scaleY/103,.7,1.12);
      clouds[level].moveTo(out[0]+r,out[1]);clouds[level].arc(out[0],out[1],r,0,TAU);
    }
    clouds.forEach((cloud,i) => {ctx.fillStyle=rgba(neutral,.15+i*.095);ctx.fill(cloud);});
  }
  function drawMarker(x,y,band,selected) {
    const dot=scaleY < 80 ? 2.0 : 2.5;
    const g=ctx.createRadialGradient(x,y,0,x,y,9);
    g.addColorStop(0,rgba(band.rgb,.42));g.addColorStop(1,rgba(band.rgb,0));
    ctx.fillStyle=g;ctx.beginPath();ctx.arc(x,y,9,0,TAU);ctx.fill();
    ctx.strokeStyle=rgba(band.rgb,selected ? .87 : .52);ctx.lineWidth=.8;
    ctx.beginPath();ctx.arc(x,y,dot+2.2,0,TAU);ctx.stroke();
    ctx.fillStyle=rgba(band.rgb,1);ctx.beginPath();ctx.arc(x,y,dot,0,TAU);ctx.fill();
    ctx.fillStyle="#fff7dc";ctx.beginPath();ctx.arc(x,y,dot*.48,0,TAU);ctx.fill();
  }
  function callout(point,band) {
    if (width<210) return;
    const label=band.name;
    ctx.font="10px 'IBM Plex Mono', monospace";
    const w=ctx.measureText(label).width+12;
    const direction=point[0]>width*.57?-1:1;
    const tip=clamp(point[0]+direction*23,w*.5+5,width-w*.5-5);
    const y=clamp(point[1]-16,15,height-21);
    const x=clamp(direction>0?tip:tip-w,5,width-w-5);
    ctx.strokeStyle=rgba(band.rgb,.74);ctx.lineWidth=.7;ctx.beginPath();
    ctx.moveTo(point[0],point[1]-4);ctx.lineTo(tip,y);ctx.stroke();
    ctx.fillStyle="rgba(26,34,34,.94)";
    ctx.beginPath();ctx.roundRect(x,y-9,w,17,4);ctx.fill();
    ctx.strokeStyle=rgba(band.rgb,.45);ctx.stroke();
    ctx.fillStyle=rgba(band.rgb,1);ctx.textBaseline="middle";ctx.fillText(label,x+6,y);
  }
  function draw(now) {
    if (!width || !height) return;
    if(scene.playing && !reduced() && !drag && lastMotion) phase+=Math.min((now-lastMotion)/1000,.14);
    lastMotion=now;
    const angle=yaw+(reduced()?0:Math.sin(phase*.15)*.13);
    const tilt=pitch+(reduced()?0:Math.sin(phase*.09)*.065);
    camera.cy=Math.cos(angle);camera.sy=Math.sin(angle);camera.cp=Math.cos(tilt);camera.sp=Math.sin(tilt);
    ctx.setTransform(ratio,0,0,ratio,0,0);ctx.clearRect(0,0,width,height);
    guides();
    const layers=Array.from({length:LEVELS},() => bands.map(() => Array.from({length:4},() => new Path2D())));
    const focus=hovered || scene.hover || scene.focus;
    hitPaths=bands.map(() => []);
    lastEndpoints=[];
    bands.forEach((band,b) => {
      const doneSteps = scene.progress[b]*STEPS;
      const centerThread=(THREADS-1)/2;
      for (let j=0;j<THREADS;j++) {
        const line=strands[b][j], pos=[0,0,0];
        const rim=(j===0||j===THREADS-1||j===centerThread)?2:0;
        let prevX=0,prevY=0,prevZ=0,prior=null;
        let tip=null;
        for(let i=0;i<=STEPS;i++) {
          project(line[i*3],line[i*3+1],line[i*3+2],pos);
          if(j===centerThread && i%2===0) hitPaths[b].push([pos[0],pos[1]]);
          if(i) {
            const level=clamp(Math.floor(((pos[2]+prevZ)*.5+1.05)*LEVELS/2.1),0,LEVELS-1);
            const pieces=layers[level][b];
            if (i-1 < doneSteps && doneSteps < i) {
              const f=doneSteps-(i-1);
              const mx=prevX+(pos[0]-prevX)*f, my=prevY+(pos[1]-prevY)*f;
              const bright=pieces[rim+1], muted=pieces[rim];
              if(prior!==bright) bright.moveTo(prevX,prevY);
              bright.lineTo(mx,my);muted.moveTo(mx,my);muted.lineTo(pos[0],pos[1]);prior=muted;
              if(j===centerThread) tip=[mx,my];
            } else {
              const path=pieces[rim+(i<=doneSteps?1:0)];
              if(path!==prior) path.moveTo(prevX,prevY);
              path.lineTo(pos[0],pos[1]);prior=path;
              if(j===centerThread && Math.abs(i-doneSteps)<1e-5) tip=[pos[0],pos[1]];
            }
          } else if(j===centerThread && doneSteps===0) tip=[pos[0],pos[1]];
          prevX=pos[0];prevY=pos[1];prevZ=pos[2];
        }
        if(j===centerThread) lastEndpoints[b]=tip || [prevX,prevY];
      }
    });
    ctx.lineJoin="round";ctx.lineCap="round";
    for(let level=0;level<LEVELS;level++) {
      if(level===2) nucleus();
      bands.forEach((band,b) => {
        const strength=focus && focus!==band.id ? .25 : 1;
        for(let k=0;k<4;k++) {
          const isBright=k%2===1,rim=k>=2;
          const alpha=(isBright ? .39+level*.12 : .10+level*.032)+(rim ? (isBright ? .16 : .075) : 0);
          ctx.strokeStyle=rgba(band.rgb,Math.min(1,alpha)*strength);
          ctx.lineWidth=(rim?1.05:.64)*clamp(scaleY/100,.78,1.08);
          ctx.stroke(layers[level][b][k]);
        }
      });
    }
    bands.forEach((band,b) => {
      if(!focus || band.id===focus) drawMarker(...lastEndpoints[b],band,band.id===focus);
    });
    const chosen=bands.findIndex(band=>band.id===focus);
    if(chosen!==-1) callout(lastEndpoints[chosen],bands[chosen]);
  }
  function loop(now) {
    frame=0;
    if(!visible||document.hidden) return;
    if(dirty || now-lastFrame>=40) { draw(now); dirty=false; lastFrame=now; }
    if(scene.playing&&!reduced()&&!drag) frame=requestAnimationFrame(loop);
  }
  function requestDraw() {
    dirty=true;
    if(!frame && visible && !document.hidden) frame=requestAnimationFrame(loop);
  }
  scene.invalidate=requestDraw;
  function pick(x,y) {
    let distance=width<220?44:64, result="";
    hitPaths.forEach((line,b) => {
      for(const p of line) {
        const d=(x-p[0])**2+(y-p[1])**2;
        if(d<distance) {distance=d;result=bands[b].id;}
      }
    });
    return result;
  }
  function canvasCoords(e) { const r=canvas.getBoundingClientRect();return [e.clientX-r.left,e.clientY-r.top]; }
  canvas.addEventListener("pointerdown",e => {
    if(!e.isPrimary || e.button!==0) return;
    drag={id:e.pointerId,x:e.clientX,y:e.clientY,yaw,pitch,moved:false};
    hovered=""; canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener("pointermove",e => {
    if(drag && drag.id===e.pointerId) {
      const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
      if(Math.hypot(dx,dy)>4) drag.moved=true;
      if(drag.moved) {
        yaw=drag.yaw+dx*.009; pitch=clamp(drag.pitch-dy*.006,-1.1,1.1);
        canvas.classList.add("dragging");canvas.style.cursor="grabbing";requestDraw();
      }
    } else if(!drag && e.pointerType==="mouse") {
      const id=pick(...canvasCoords(e));
      if(id!==hovered) {hovered=id;canvas.style.cursor=id?"pointer":"grab";requestDraw();}
    }
  });
  function endDrag(e,cancelled) {
    if(!drag || drag.id!==e.pointerId) return;
    const click=!cancelled&&!drag.moved;
    drag=null;canvas.classList.remove("dragging");canvas.style.cursor="grab";
    if(canvas.hasPointerCapture(e.pointerId)) canvas.releasePointerCapture(e.pointerId);
    if(click) {const id=pick(...canvasCoords(e));if(id) scene.select(id);}
    requestDraw();
  }
  canvas.addEventListener("pointerup",e=>endDrag(e,false));
  canvas.addEventListener("pointercancel",e=>endDrag(e,true));
  canvas.addEventListener("lostpointercapture",e=>endDrag(e,true));
  canvas.addEventListener("pointerleave",() => {if(hovered){hovered="";requestDraw();}});
  canvas.addEventListener("keydown",e => {
    if(!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown","Home","Enter","Escape"].includes(e.key)) return;
    e.preventDefault();
    if(e.key==="ArrowLeft") yaw-=.14;
    if(e.key==="ArrowRight") yaw+=.14;
    if(e.key==="ArrowUp") pitch=clamp(pitch+.12,-1.1,1.1);
    if(e.key==="ArrowDown") pitch=clamp(pitch-.12,-1.1,1.1);
    if(e.key==="Home"){yaw=-.17;pitch=.12;phase=0;}
    if(e.key==="Enter") {
      const next=bands.findIndex(band=>band.id===scene.focus)+1;
      scene.select(next===bands.length?scene.focus:bands[next].id);
    }
    if(e.key==="Escape" && scene.focus) scene.select(scene.focus);
    requestDraw();
  });
  new ResizeObserver(resize).observe(canvas);
  const observer=new IntersectionObserver(entries => {visible=entries[0].isIntersecting;lastMotion=0;if(visible)requestDraw();});
  observer.observe(canvas);
  document.addEventListener("visibilitychange",()=>{lastMotion=0;if(!document.hidden)requestDraw();});
  scene.motion.addEventListener("change",requestDraw);
  resize();
})();
