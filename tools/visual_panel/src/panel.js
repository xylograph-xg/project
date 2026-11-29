// Shared browser controls extracted from SciPlot's chart and free-canvas views.
export class VisualWorkspace extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' }).innerHTML = `
      <style>
        :host{display:flex;flex-direction:column;height:100%;min-height:0}
        .body{display:flex;flex:1;min-height:0}
        aside{display:flex;flex-direction:column;width:var(--panel-side,18rem);flex:none;min-height:0;background:var(--bg-panel,white)}
        .left{border-right:1px solid var(--border,#dedede)}
        .right{border-left:1px solid var(--border,#dedede)}
        aside[hidden]{display:none}
        main{flex:1;min-width:0;min-height:0}
      </style>
      <slot name="toolbar"></slot><div class="body"><aside class="left"><slot name="navigation"></slot></aside>
      <main><slot></slot></main><aside class="right"><slot name="inspector"></slot></aside></div>`;
    for (const slot of this.shadowRoot.querySelectorAll('aside slot')) {
      const update = () => { slot.parentElement.hidden = !slot.assignedElements().length; };
      slot.addEventListener('slotchange', update);
      update();
    }
  }
}

export class VisualViewport extends HTMLElement {
  static observedAttributes = ['width', 'height', 'controls'];
  constructor() {
    super();
    this.manual = null;
    this.attachShadow({ mode: 'open' }).innerHTML = `
      <style>
        :host{display:block;position:relative;min-height:0;flex:1;background:var(--bg-canvas,#e9e9e9)}
        .scroll{position:absolute;inset:0;overflow:auto;display:flex;padding:24px;box-sizing:border-box}
        .extent{margin:auto;position:relative;flex:none}
        .surface{position:absolute;inset:0 auto auto 0;transform-origin:top left}
        nav{position:absolute;bottom:12px;right:12px;display:flex;align-items:center;background:var(--bg-panel,white);color:var(--text-2,#444);border:1px solid var(--border,#ddd);border-radius:8px;padding:3px;font:12px system-ui}
        nav[hidden]{display:none}button{border:0;background:none;color:inherit;cursor:pointer;min-width:26px;height:26px}
        output{min-width:4ch;text-align:center}button:hover{background:#8882}
      </style>
      <div class="scroll"><div class="extent"><div class="surface"><slot></slot></div></div></div>
      <slot name="overlay"></slot><nav aria-label="Zoom"><button title="Zoom out">−</button><output></output>
      <button title="Zoom in">+</button><button title="Fit">⊡</button></nav>`;
    const buttons = this.shadowRoot.querySelectorAll('button');
    buttons[0].onclick = () => this.setZoom(this.zoom - .1);
    buttons[1].onclick = () => this.setZoom(this.zoom + .1);
    buttons[2].onclick = () => this.setZoom(null);
    this.observer = new ResizeObserver(() => this.update());
  }
  connectedCallback() { this.observer.observe(this); this.update(); }
  disconnectedCallback() { this.observer.disconnect(); }
  attributeChangedCallback() { this.update(); }
  setZoom(value) {
    this.manual = value === null ? null : Math.max(.2, Math.min(3, value));
    this.update();
  }
  update() {
    const width = Number(this.getAttribute('width')), height = Number(this.getAttribute('height'));
    if (!(width > 0 && height > 0)) return;
    this.zoom = this.manual ?? Math.max(.2, Math.min((this.clientWidth - 48) / width,
      (this.clientHeight - 48) / height, 2));
    const extent = this.shadowRoot.querySelector('.extent'), surface = this.shadowRoot.querySelector('.surface');
    Object.assign(extent.style, {width: width * this.zoom + 'px', height: height * this.zoom + 'px'});
    Object.assign(surface.style, {width: width + 'px', height: height + 'px', transform: 'scale(' + this.zoom + ')'});
    this.shadowRoot.querySelector('output').value = Math.round(this.zoom * 100) + '%';
    this.shadowRoot.querySelector('nav').hidden = !this.hasAttribute('controls');
  }
}

customElements.define('visual-workspace', VisualWorkspace);
customElements.define('visual-viewport', VisualViewport);
