"use strict";

// Perspective camera with a CPU renderer so file:// works without WebGL or a CDN.
class OrbitView {
  constructor(canvas, choose, hover) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.choose = choose;
    this.hover = hover;
    this.points = [];
    this.links = [];
    this.hits = [];
    this.labels = [];
    this.pointers = new Map();
    this.yaw = 0;
    this.pitch = 0;
    this.zoom = 1;
    this.hot = null;
    this.frame = 0;
    this.bind();
    this.resize = new ResizeObserver(() => this.invalidate());
    this.resize.observe(canvas);
  }

  setScene(points, links, focus) {
    this.points = points;
    this.links = links;
    this.focus = focus;
    this.hits = [];
    this.labels = [];
    this.hot = null;
    this.hover(null);
    this.reset();
  }

  reset() {
    this.yaw = 0;
    this.pitch = 0;
    this.zoom = 1;
    this.panX = 0;
    this.panY = 0;
    this.invalidate();
  }

  scale(factor, anchor) {
    const prev = this.zoom;
    this.zoom = Math.max(0.45, Math.min(8, this.zoom * factor));
    if (anchor) {
      const rect = this.canvas.getBoundingClientRect();
      const x = anchor.x - rect.left - rect.width/2;
      const y = anchor.y - rect.top - rect.height/2;
      this.panX = x - (x-this.panX)*this.zoom/prev;
      this.panY = y - (y-this.panY)*this.zoom/prev;
    }
    this.invalidate();
  }

  rotate(dx, dy) {
    this.yaw += dx * 0.008;
    this.pitch = Math.max(-1.52, Math.min(1.52, this.pitch - dy * 0.008));
    this.invalidate();
  }

  invalidate() {
    if (this.frame) return;
    this.frame = requestAnimationFrame(() => {
      this.frame = 0;
      this.draw();
    });
  }

  draw() {
    const {canvas, ctx} = this;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(w*dpr) || canvas.height !== Math.round(h*dpr)) {
      canvas.width = Math.round(w*dpr);
      canvas.height = Math.round(h*dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const cy = Math.cos(this.yaw), sy = Math.sin(this.yaw);
    const cp = Math.cos(this.pitch+.12), sp = Math.sin(this.pitch+.12);
    const unit = Math.min(w * (w<540 ? .31 : .39), h * .43) * this.zoom;
    const project = ({x,y,z}) => {
      const a = x*cy + z*sy, b = z*cy - x*sy;
      const depth = y*sp + b*cp;
      const perspective = 3.6/(3.6-depth);
      return {x:w/2+this.panX+a*perspective*unit, y:h/2+this.panY+(y*cp-b*sp)*perspective*unit, depth, perspective};
    };
    // Reference rings share the camera transform, so their tilt tracks rotation.
    const orbitMap = this.points.some(n => n.type==="overview");
    if (orbitMap) {
      for (const radius of [.65, 1, 1.34]) {
        const ringPoint = (angle, scale=1) => project({
          x:1.12*radius*scale*Math.cos(angle),
          y:.72*radius*scale*Math.sin(angle),
          z:.25*radius*scale*Math.sin(angle+.3)
        });
        ctx.strokeStyle = radius===1 ? "#94abc739" : "#94abc71e";
        ctx.lineWidth = .8;
        ctx.setLineDash(radius===1 ? [] : [2,6]);
        ctx.beginPath();
        for (let i=0;i<=128;i++) {
          const p=ringPoint(i*Math.PI/64);
          if (i===0) ctx.moveTo(p.x,p.y);
          else ctx.lineTo(p.x,p.y);
        }
        ctx.stroke();
        ctx.setLineDash([]);
        if (radius===1.34) {
          ctx.beginPath();
          for (let i=0;i<72;i++) {
            const angle=i*Math.PI/36;
            const p=ringPoint(angle), q=ringPoint(angle,i%6===0 ? 1.036 : 1.014);
            ctx.moveTo(p.x,p.y); ctx.lineTo(q.x,q.y);
          }
          ctx.stroke();
        }
      }
    }
    const placed = this.points.map(n => {
      const v = project(n);
      const r = Math.max(2, n.size * v.perspective * Math.sqrt(this.zoom) * (w < 480 ? .82 : 1));
      return {...v, n, r};
    }).sort((a,b) => a.depth-b.depth);
    const coords = new Map(placed.map(p => [p.n.id,p]));
    const colors = {branch:"#9baabf", prior:"#82b9c7", use:"#d6b583"};
    const near = new Set([this.hot]);
    for (const l of this.links) {
      if (l.from===this.hot) near.add(l.to);
      if (l.to===this.hot) near.add(l.from);
    }
    for (const l of this.links) {
      const a = coords.get(l.from), b = coords.get(l.to);
      if (!a || !b) continue;
      const active = l.from===this.hot || l.to===this.hot;
      const semantic = l.type!=="branch";
      const color = semantic ? colors[l.type] : b.n.color;
      ctx.strokeStyle = color;
      const base = l.type==="use" ? .68 : l.type==="prior" ? .13 : placed.length>180 ? .19 : .48;
      ctx.globalAlpha = active ? .95 : this.hot ? base*.27 : base;
      ctx.lineWidth = active ? 1.8 : .95;
      ctx.setLineDash(l.type==="prior" ? [3,6] : []);
      const dx=b.x-a.x, dy=b.y-a.y;
      const bend=semantic ? .15 : .035;
      const cx=a.x+dx*.68-dy*bend, cy=a.y+dy*.68+dx*bend;
      ctx.beginPath(); ctx.moveTo(a.x,a.y);
      ctx.bezierCurveTo(a.x+dx*.32-dy*bend,a.y+dy*.32+dx*bend,cx,cy,b.x,b.y);
      ctx.stroke();
      if (semantic && (l.type==="use" || active || !orbitMap)) {
        const angle=Math.atan2(b.y-cy,b.x-cx);
        const x=b.x-(b.r+2)*Math.cos(angle), y=b.y-(b.r+2)*Math.sin(angle);
        ctx.fillStyle=color;
        ctx.beginPath(); ctx.moveTo(x,y);
        ctx.lineTo(x-7*Math.cos(angle-.45),y-7*Math.sin(angle-.45));
        ctx.lineTo(x-7*Math.cos(angle+.45),y-7*Math.sin(angle+.45)); ctx.fill();
      }
    }
    ctx.setLineDash([]);
    for (const p of placed) {
      const {n,x,y,r} = p;
      const selected = n.id===this.focus || n.id===this.hot;
      ctx.globalAlpha = this.hot && !near.has(n.id) ? .2 : Math.max(.62,Math.min(1,.88+p.depth*.18));
      if (n.size>=8 || selected) {
        const glow=ctx.createRadialGradient(x,y,0,x,y,r*3.1);
        glow.addColorStop(0,n.color+"52"); glow.addColorStop(1,n.color+"00");
        ctx.fillStyle=glow; ctx.fillRect(x-r*3.1,y-r*3.1,r*6.2,r*6.2);
        ctx.strokeStyle=n.color+"85"; ctx.lineWidth=.85;
        ctx.beginPath(); ctx.arc(x,y,r*1.42,0,Math.PI*2); ctx.stroke();
      }
      ctx.fillStyle=n.color;
      ctx.beginPath(); ctx.arc(x,y,r*(n.size>=8 ? .7 : .9),0,Math.PI*2); ctx.fill();
      if (selected) {
        ctx.strokeStyle=n.color; ctx.lineWidth=1.2;
        ctx.beginPath(); ctx.arc(x,y,r*1.14,0,Math.PI*2); ctx.stroke();
      }
    }
    ctx.globalAlpha=1;
    const labels = placed.filter(p => p.n.id===this.hot || p.n.id===this.focus ||
      (this.zoom<.65 ? p.n.size>=8 : p.n.label || (this.zoom>1.25 && (p.n.type!=="family" || this.zoom>2))));
    labels.sort((a,b) => Number(b.n.id===this.hot)-Number(a.n.id===this.hot) ||
      Number(near.has(b.n.id))-Number(near.has(a.n.id)) || b.n.size-a.n.size || b.depth-a.depth);
    const occupied = [];
    this.labels = [];
    for (const {n,x,y,r} of labels) {
      const maxChars = w<480 ? 13 : 22;
      const title = n.title.length>maxChars ? n.title.slice(0,maxChars-1)+"…" : n.title;
      ctx.font = (n.type==="overview" ? "600 16px" : n.size>=8 ? "550 14px" : "12px") + " 'PingFang SC',sans-serif";
      const tw = ctx.measureText(title).width;
      const left = Math.max(4,Math.min(w-tw-8,x-tw/2-3));
      const top = y+r*1.5+3;
      if (top < 0 || top+20 > h || x < 0 || x > w) continue;
      const box = [left,top,left+tw+6,top+19];
      if (occupied.some(v => box[0]<v[2] && box[2]>v[0] && box[1]<v[3] && box[3]>v[1])) continue;
      occupied.push(box);
      this.labels.push({box,n});
      ctx.globalAlpha = this.hot && !near.has(n.id) ? .25 : 1;
      ctx.lineWidth=4; ctx.lineJoin="round"; ctx.strokeStyle="#172132";
      ctx.strokeText(title,left+3,top+14);
      ctx.fillStyle=n.type==="overview" ? n.color : "#ebeff8"; ctx.fillText(title,left+3,top+14);
    }
    ctx.globalAlpha=1;
    this.hits = placed;
  }

  hit(event) {
    const rect = this.canvas.getBoundingClientRect();
    const x = event.clientX-rect.left, y = event.clientY-rect.top;
    let best = null, distance = Infinity;
    for (const p of this.hits) {
      const d = Math.hypot(p.x-x,p.y-y);
      if (d <= Math.max(9,p.r+3) && d <= distance) {best=p.n; distance=d;}
    }
    if (best) return best;
    const label = this.labels.find(({box:b}) => x>=b[0] && x<=b[2] && y>=b[1] && y<=b[3]);
    return label?.n;
  }

  bind() {
    const c = this.canvas;
    const span = () => {
      const [a,b] = this.pointers.values();
      return Math.hypot(a.x-b.x,a.y-b.y);
    };
    c.addEventListener("wheel", e => {
      e.preventDefault();
      this.scale(Math.exp(-Math.sign(e.deltaY)*Math.min(.18,Math.abs(e.deltaY)*.003)), {x:e.clientX,y:e.clientY});
    }, {passive:false});
    c.addEventListener("pointerdown", e => {
      if (e.button !== 0) return;
      c.setPointerCapture(e.pointerId);
      this.pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
      this.dragged = this.pointers.size>1;
      this.travel = 0;
      this.hot = null;
      this.hover(null);
    });
    c.addEventListener("pointermove", e => {
      const last = this.pointers.get(e.pointerId);
      if (!last) {
        const n = this.hit(e);
        this.hot = n?.id;
        c.style.cursor = n ? "pointer" : "grab";
        this.hover(n);
        this.invalidate();
        return;
      }
      const pinching = this.pointers.size === 2;
      const previous = pinching ? span() : 0;
      const dx = e.clientX-last.x, dy = e.clientY-last.y;
      last.x=e.clientX; last.y=e.clientY;
      this.travel += Math.hypot(dx,dy);
      this.dragged ||= this.travel>4;
      if (pinching && previous>0) {
        const [a,b]=this.pointers.values();
        this.panX += dx/2; this.panY += dy/2;
        this.scale(span()/previous,{x:(a.x+b.x)/2,y:(a.y+b.y)/2});
      } else if (this.dragged && e.shiftKey) {
        this.panX += dx; this.panY += dy;
        this.invalidate();
      } else if (this.dragged) this.rotate(dx,dy);
    });
    const release = (e, select) => {
      if (!this.pointers.delete(e.pointerId)) return;
      if (select && !this.dragged && !this.pointers.size) {
        const n = this.hit(e); if (n) this.choose(n.id);
      }
    };
    c.addEventListener("pointerup", e => release(e,true));
    c.addEventListener("pointercancel", e => release(e,false));
    c.addEventListener("lostpointercapture", e => release(e,false));
    c.addEventListener("pointerleave", () => {this.hot=null; this.hover(null); this.invalidate();});
    c.addEventListener("keydown", e => {
      const movements = {ArrowLeft:[-14,0],ArrowRight:[14,0],ArrowUp:[0,-14],ArrowDown:[0,14]};
      if (movements[e.key]) {e.preventDefault(); this.rotate(...movements[e.key]);}
      if (e.key==="+" || e.key==="=") this.scale(1.2);
      if (e.key==="-") this.scale(1/1.2);
      if (e.key==="Home") {e.preventDefault(); this.reset();}
    });
  }
}
