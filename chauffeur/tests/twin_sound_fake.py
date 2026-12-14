"""Recording Web Audio fake: observe the engine through the public voice contract."""
class TwinAvailability:
    """MA players/get responses, including a delayed attach or a failed read."""
    def __init__(self):
        self.available = True
        self.attach_at = None

    def read(self, now):
        if self.attach_at is not None and now >= self.attach_at:
            self.available = True
        return None if self.available is None else {'available': self.available}


FAKE_AUDIO = r"""
const contexts=[];
const stored=new Map();globalThis.localStorage={getItem:k=>stored.get(k)??null,setItem:(k,v)=>stored.set(k,String(v)),clear:()=>stored.clear()};
const param=v=>({value:v,calls:[],setTargetAtTime(x,t,c){this.value=x;this.calls.push([x,t,c]);},setValueAtTime(x){this.value=x;}});
class AudioNode {constructor(ctx,kind){this.kind=kind;this.out=[];ctx.nodes.push(this);}connect(n){this.out.push(n);return n;}disconnect(){this.out=[];}}
class AudioContext {
 constructor(){contexts.push(this);this.sampleRate=1000;this.currentTime=0;this.nodes=[];this.destination={};this.listener={};this.state='suspended';this.suspended=0;this.resumed=0;this.closed=0;
  for(const key of ['positionX','positionY','positionZ','forwardX','forwardY','forwardZ','upX','upY','upZ'])this.listener[key]=param(0);}
 node(kind,extra={}){return Object.assign(new AudioNode(this,kind),extra);}
 createGain(){return this.node('gain',{gain:param(1)});}
 createBiquadFilter(){return this.node('biquad',{frequency:param(350),Q:param(1),gain:param(0)});}
 createBufferSource(){return this.node('buffer',{playbackRate:param(1),start(){},stop(){this.stopped=true;}});}
 createWaveShaper(){return this.node('shaper',{curve:null});}
 createChannelMerger(channels){return this.node('merger',{channels});}
 createOscillator(){return this.node('oscillator',{frequency:param(440),setPeriodicWave(wave){this.wave=wave;},start(){},stop(){this.stopped=true;}});}
 createPeriodicWave(real,imag){return {real,imag};}
 createDynamicsCompressor(){return this.node('compressor');}
 createConvolver(){return this.node('convolver');}
 createStereoPanner(){return this.node('stereo',{pan:param(0)});}
 createPanner(){return this.node('panner',{positionX:param(0),positionY:param(0),positionZ:param(0)});}
 createBuffer(channels,length,rate){const rows=Array.from({length:channels},()=>new Float32Array(length));return {length,sampleRate:rate,getChannelData:i=>rows[i]};}
 resume(){this.resumed++;this.state='running';return Promise.resolve();}suspend(){this.suspended++;this.state='suspended';return Promise.resolve();}close(){this.closed++;this.state='closed';return Promise.resolve();}
}
globalThis.AudioContext=AudioContext;
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
const listener={position:[0,1.2192,0],forward:[0,0,-1],up:[0,1,0]};
const update=(engine,extra={})=>engine.update({states:{},stale:false,weather:{},listener,cameraDistanceFt:150,seconds:0,...extra});
const plan=n=>({effect_fixtures:Array.from({length:n},(_,i)=>({id:'f'+i,type:'fountain',ref:'absolute',at:[i,0,4]}))});
"""
