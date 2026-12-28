// Mikrofonu 40 ms'lik, 16 kHz, 16 bitlik parçalara böler (Google 20-100 ms öneriyor).
class Mikrofon extends AudioWorkletProcessor {
  constructor() {
    super();
    this.parca = new Int16Array(640);
    this.dolu = 0;
    this.guc = 0;
  }
  process([giris]) {
    const ses = giris[0];
    if (!ses) return true;
    for (const x of ses) {
      const v = Math.max(-1, Math.min(1, x));
      this.guc += v * v;
      this.parca[this.dolu++] = v * 32767;
      if (this.dolu === 640) {
        const pcm = this.parca.slice().buffer;
        this.port.postMessage({ pcm, guc: Math.sqrt(this.guc / 640) }, [pcm]);
        this.dolu = this.guc = 0;
      }
    }
    return true;
  }
}
registerProcessor('mikrofon', Mikrofon);
