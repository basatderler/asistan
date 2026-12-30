const $ = (id) => document.getElementById(id);
const DURUMLAR = { kapali: 'Mikrofon kapalı', bekliyor: '“Asistan” demenizi bekliyorum', baglaniyor: 'Bağlanıyor…', dinliyor: 'Dinliyorum', konusuyor: 'Konuşuyorum', bakiyor: 'Bakıyorum…' };
const TEMPO_ADI = { canli: 'Canlı', normal: 'Normal', yavas: 'Yavaş' };
const SESSIZLIK_MS = 90_000; // bu kadar kimse konuşmazsa mikrofon kapanır
const KONUSMA_ESIGI = 0.012; // kullanıcının ses düzeyi öğrenilene kadar
const ONAY_MS = 45_000; // onay beklenirken daha geç uyur
const YANIT_MS = 6000; // söylenene yanıt gelmesi için bu kadar beklemeden uyuma
const BASKA_PENCERE = 4001;
const PENCEREDE = Boolean(window.chrome?.webview); // Asistan'ın kendi penceresi mi, tarayıcı sekmesi mi

let acik = null; // { ws, akis, giris, cikis } mikrofon açıkken
let calanlar = new Set();
let sira = 0; // bir sonraki ses parçasının başlayacağı an
let esik = KONUSMA_ESIGI; // bundan kısık sesler uzaktan geliyor (televizyon)
let sonSoz = 0; // son sözün yazıya döküldüğü an
let sonSes = 0; // senin sesinin en son duyulduğu an
let sonHareket = 0;
let sonYanit = 0; // asistanın en son bir şey yaptığı an: uyku buna göre. Televizyonun sesi uyanık tutmasın
let ilkParca = true;
let balon = null;
let sonAsistan = '';
let sen = '';
let asistan = '';
let kisayol = false;
let uyandirma = false; // "Asistan" deyince uyanma açık mı
let uykuMs = 15_000;
let uyanma = null; // uyandırma testi sürerken { i, duyulan }
let sagir = false; // hatırlatma okunurken mikrofon sessizlik gönderir

const olcum = { sureler: [], yanki: 0 };

/** Sunucu bu sayfayı artık tanımıyorsa sayfa sessizce durmasın: yenilenince nedenini yazan sayfa gelir. */
const fetch = async (...istek) => {
  const r = await window.fetch(...istek);
  if (r.status === 403) location.reload();
  return r;
};

function durum(ad) {
  document.body.dataset.durum = ad;
  komut({ tur: 'durum', ad }); // WinRust'ın dinamik adası da göstersin
  $('durum').textContent = DURUMLAR[ad];
  $('dugme').setAttribute('aria-pressed', String(ad !== 'kapali' && ad !== 'bekliyor'));
  const tus = `düğmeye veya Boşluk’a basın${kisayol ? ' (her yerden: Ctrl+Alt+Boşluk)' : ''}`;
  $('ipucu').textContent = ad === 'kapali' ? `Konuşmak için ${tus}` : ad === 'bekliyor' ? `Şu an ses bu bilgisayardan çıkmıyor. Hemen konuşmak için ${tus}` : `Sözünü kesebilirsiniz. ${uyandirma ? 'Bitirmek' : 'Kapatmak'} için yeniden basın`;
}
const uyuyor = () => document.body.dataset.durum === 'bekliyor';
const goster = () => fetch('/goster', { method: 'POST' }); // pencere görünmezken kullanıcının eli gerekirse
const komut = (k) => acik?.ws?.readyState === WebSocket.OPEN && acik.ws.send(JSON.stringify(k));

function yaz(kim, metin) {
  if (!balon || balon.className !== kim) {
    balon = document.createElement('p');
    balon.className = kim;
    $('konusma').append(balon);
  }
  balon.textContent += metin;
  $('konusma').scrollTop = $('konusma').scrollHeight;
}
const bilgi = (metin) => ((balon = null), yaz('bilgi', metin), (balon = null));

// -- mikrofon ve hoparlör --------------------------------------------------------------

/** `bekle`: Gemini'ye bağlanmadan yalnızca "Asistan" sözünü dinle. */
async function ac(bekle = false) {
  if (acik) return;
  $('hata').textContent = '';
  durum('baglaniyor');
  const bu = (acik = {});
  try {
    if (!PENCEREDE && (await navigator.permissions.query({ name: 'microphone' })).state === 'prompt') await goster();
    // Otomatik yükseltme televizyonu yakındaymış gibi duyuruyor. Uyandırma açıkken gerekmez: düzey "Asistan" sözünden öğreniliyor (yakin_ses.py)
    bu.akis = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: !uyandirma, channelCount: 1 } });
    if (acik !== bu) return bu.akis.getTracks().forEach((t) => t.stop());
    bu.giris = new AudioContext({ sampleRate: 16000 });
    bu.cikis = new AudioContext({ sampleRate: 24000 });
    await bu.giris.audioWorklet.addModule('/web/mikrofon.js');
    bu.akis.getAudioTracks()[0].onended = () => acik === bu && (kapat(), yenidenBekle()); // mikrofon çıkarıldı veya bilgisayar uyudu
    if (acik !== bu) return;
  } catch (e) {
    kapat();
    if (e.name === 'NotAllowedError') goster();
    else if (bekle) yenidenBekle();
    $('hata').textContent = e.name === 'NotAllowedError' ? `Mikrofon izni verilmedi. ${PENCEREDE ? 'Windows Ayarları > Gizlilik ve güvenlik > Mikrofon bölümünden masaüstü uygulamalarına' : 'Adres çubuğundaki kilit simgesinden'} izin verin.` : `Mikrofon açılamadı: ${e.message}`;
    return;
  }
  const ws = (bu.ws = new WebSocket(`ws://${location.host}/ses${bekle ? '?bekle=1' : ''}`));
  ws.onopen = () => komut({ tur: 'bekleme', acik: uyandirma });
  ws.binaryType = 'arraybuffer';
  ws.onmessage = (m) => (typeof m.data === 'string' ? olay(JSON.parse(m.data)) : cal(m.data));
  ws.onclose = (e) => {
    if (acik !== bu) return;
    kapat();
    if (e.code !== BASKA_PENCERE && !$('anahtarkutu').open) yenidenBekle();
  };
  const dugum = new AudioWorkletNode(bu.giris, 'mikrofon');
  dugum.port.onmessage = ({ data }) => {
    if (ws.readyState === WebSocket.OPEN) ws.send(sagir ? new ArrayBuffer(data.pcm.byteLength) : data.pcm);
    $('dugme').style.setProperty('--guc', 1 + Math.min(0.35, (0.04 * data.guc) / esik));
    if (data.guc > esik && !calanlar.size) sonSes = performance.now();
    const bos = performance.now() - sonHareket;
    if (uyuyor()) return;
    if (uyandirma && !sinav) {
      const [gecen, sinir] = [performance.now() - sonYanit, onayNo === null ? uykuMs : ONAY_MS];
      const yanitGelecek = sonSoz > sonYanit && performance.now() - sonSoz < YANIT_MS;
      // Cümlenin ortasında uyuma, ama aralıksız ses varsa (müzik, televizyon) sonsuza kadar da bekleme
      if (!calanlar.size && gecen > sinir && ((performance.now() - sonSes > 1500 && !yanitGelecek) || gecen > Math.max(sinir, 4 * uykuMs))) {
        sonYanit = performance.now();
        komut({ tur: 'uyu' });
      }
    } else if (bos > SESSIZLIK_MS) {
      kapat();
      bilgi('Uzun süre konuşma olmadı, mikrofonu kapattım.');
    }
  };
  // Çıkışa bağlı olmayan düğüm çalıştırılmayabilir: sessizce bağla.
  const sessiz = bu.giris.createGain();
  sessiz.gain.value = 0;
  bu.giris.createMediaStreamSource(bu.akis).connect(dugum).connect(sessiz).connect(bu.giris.destination);
  sonHareket = performance.now();
  ilkParca = true;
}

function kapat() {
  const bu = acik;
  acik = null;
  sustur();
  bu?.akis?.getTracks().forEach((t) => t.stop());
  bu?.giris?.close();
  bu?.cikis?.close();
  bu?.ws?.close();
  balon = null;
  if (uyanma) uyanmaBitir();
  durum('kapali');
}

/** Uyandırma açıkken kopan mikrofonu veya bağlantıyı geri getirir. */
function yenidenBekle() {
  setTimeout(() => uyandirma && !acik && ac(true), 4000);
}

function sustur() {
  for (const k of calanlar) k.stop();
  calanlar.clear();
  sira = 0;
}

function cal(veri) {
  const cikis = acik?.cikis;
  if (!cikis || cikis.state === 'closed') return;
  const pcm = new Int16Array(veri);
  const tampon = cikis.createBuffer(1, pcm.length, 24000);
  const kanal = tampon.getChannelData(0);
  for (let i = 0; i < pcm.length; i++) kanal[i] = pcm[i] / 32768;
  if (ilkParca) {
    ilkParca = false;
    if (sonSes) {
      const sn = (performance.now() - sonSes) / 1000;
      if (sn < 20) olcum.sureler.push(sn);
    }
    durum('konusuyor');
  }
  const kaynak = cikis.createBufferSource();
  kaynak.buffer = tampon;
  kaynak.connect(cikis.destination);
  sira = Math.max(cikis.currentTime + 0.04, sira);
  kaynak.start(sira);
  sira += tampon.duration;
  calanlar.add(kaynak);
  sonHareket = performance.now();
  kaynak.onended = () => {
    calanlar.delete(kaynak);
    sonHareket = sonYanit = performance.now();
    if (!calanlar.size && acik) durum('dinliyor');
  };
}

// -- sunucudan gelenler ----------------------------------------------------------------

const sade = (s) => s.toLocaleLowerCase('tr').replace(/[^\p{L}\p{N}\s]/gu, ' ').split(/\s+/).filter(Boolean);

/** İki cümlenin ortak kelime oranı (sıra korunarak), 0-1. `icinde`: a, b'nin bir parçası mı? */
function benzerlik(a, b, icinde = false) {
  const [x, y] = [sade(a), sade(b)];
  if (!x.length || !y.length) return 0;
  const t = Array.from({ length: x.length + 1 }, () => new Array(y.length + 1).fill(0));
  for (let i = 1; i <= x.length; i++) for (let j = 1; j <= y.length; j++) t[i][j] = x[i - 1] === y[j - 1] ? t[i - 1][j - 1] + 1 : Math.max(t[i - 1][j], t[i][j - 1]);
  return t[x.length][y.length] / (icinde ? x.length : Math.max(x.length, y.length));
}

function turBitti() {
  if (sen && sade(sen).length >= 4 && benzerlik(sen, sonAsistan, true) >= 0.8) olcum.yanki++;
  if (sinav && sen) sinavIsle(sen);
  sen = '';
  ilkParca = true;
}

function olay(o) {
  sonHareket = performance.now();
  if (o.tur !== 'sen' && o.tur !== 'bitti') sonYanit = sonHareket;
  if (o.tur === 'hazir') durum('dinliyor');
  else if (o.tur === 'bekliyor') {
    sustur();
    sen = asistan = '';
    balon = null;
    durum('bekliyor');
  } else if (o.tur === 'uyandi') {
    esik = o.esik ?? KONUSMA_ESIGI;
    cin();
    if (uyanma) return uyanmaIsle(true);
    $('hata').textContent = '';
    ilkParca = true;
    durum('dinliyor'); // bağlanırken söylenenler sırada bekliyor, kaybolmuyor
  }
  else if (o.tur === 'yeniden') durum('baglaniyor');
  else if (o.tur === 'sen') {
    if (!sen) sonAsistan = asistan;
    sen += o.metin;
    sonSoz = performance.now();
    asistan = '';
    yaz('sen', o.metin);
  } else if (o.tur === 'asistan') {
    asistan += o.metin;
    yaz('asistan', o.metin);
  } else if (o.tur === 'kesildi') {
    sustur();
    turBitti();
    balon = null;
    durum('dinliyor');
  } else if (o.tur === 'bitti') turBitti();
  else if (o.tur === 'is') {
    if (!calanlar.size) durum('bakiyor');
    $('durum').textContent = `${o.metin}…`;
  } else if (o.tur === 'ayar') {
    $('ses').value = o.ayar.ses;
    $('tempo').value = o.ayar.tempo;
    uyandirmaUygula(o.ayar.uyandirma === 'acik');
    $('ekran').checked = o.ayar.ekran === 'acik';
  } else if (o.tur === 'kaynak') kaynaklar(o.liste);
  else if (o.tur === 'hata' && uyandirma && !['anahtar', 'uyandirma'].includes(o.kod)) {
    $('hata').textContent = o.metin;
    soyle(o.metin); // pencere küçükken de duyulsun
  } else if (o.tur === 'hata') {
    if (o.kod === 'uyandirma') uyandirma = $('uyandirma').checked = false;
    kapat();
    $('hata').textContent = o.metin;
    if (o.kod === 'anahtar') anahtarSor();
  }
}

function kaynaklar(liste) {
  const p = document.createElement('p');
  p.className = 'bilgi';
  p.append('Kaynak: ');
  liste.forEach((k, i) => {
    const a = document.createElement('a');
    if (!/^https?:\/\//.test(k.adres)) return;
    Object.assign(a, { href: k.adres, target: '_blank', rel: 'noopener', textContent: k.ad });
    p.append(i ? ', ' : '', a);
  });
  $('konusma').append(p);
}

// -- 20 cümlelik test ------------------------------------------------------------------

const CUMLELER = [
  'Bugün hava nasıl olacak?', 'Bana kısa bir fıkra anlat.', 'Yarın sabah erken kalkmam lazım.', 'Türkiye’nin en yüksek dağı hangisi?', 'Akşam yemeği için ne önerirsin?',
  'Çok hızlı konuşuyorsun, biraz yavaşla.', 'Dolar bugün kaç lira?', 'Müzik dinlemek istiyorum ama kararsızım.', 'Şu an saat kaç, biliyor musun?', 'İstanbul’dan Ankara’ya trenle ne kadar sürer?',
  'Güzel bir kitap tavsiye eder misin?', 'Dün gece hiç uyuyamadım.', 'Kahve mi çay mı daha faydalı?', 'Son dakika haberlerini özetler misin?', 'Köpeğimin adı Karabaş, çok yaramaz.',
  'Fotosentez nedir, basitçe açıkla.', 'Hafta sonu nereye gidebilirim?', 'Beni duyabiliyor musun?', 'Üzgünüm, yanlış söyledim, boş ver.', 'Teşekkür ederim, şimdilik bu kadar.',
];
let sinav = null;

function sinavGoster() {
  $('ilerleme').textContent = `Cümle ${sinav.i + 1} / ${CUMLELER.length} · doğru anlaşılan ${sinav.liste.filter((x) => x.dogru).length}`;
  $('cumle').textContent = CUMLELER[sinav.i];
}

function sinavIsle(duyulan) {
  const beklenen = CUMLELER[sinav.i];
  const puan = benzerlik(beklenen, duyulan);
  sinav.liste.push({ beklenen, duyulan: duyulan.trim(), dogru: puan >= 0.75, puan: Math.round(puan * 100) / 100 });
  $('sonuc').textContent = puan >= 0.75 ? 'Doğru anlaşıldı.' : `Şöyle duydum: “${duyulan.trim()}”`;
  if (++sinav.i < CUMLELER.length) sinavGoster();
  else sinavBitir();
}

async function sinavBitir() {
  const { liste } = sinav;
  sinav = null;
  $('sinav').hidden = true;
  $('sinavac').hidden = false;
  if (!liste.length) return;
  const s = [...olcum.sureler].sort((a, b) => a - b);
  const orta = s.length ? s[Math.floor(s.length / 2)] : null;
  const dogru = liste.filter((x) => x.dogru).length;
  bilgi(`Test bitti: ${liste.length} cümlenin ${dogru} tanesi doğru anlaşıldı${orta ? `, yanıta genelde ${orta.toFixed(1).replace('.', ',')} saniyede başladı` : ''}, kendi sesine yanıt ${olcum.yanki}.`);
  await fetch('/sinav', { method: 'POST', body: JSON.stringify({ tarih: new Date().toISOString(), dogru, toplam: liste.length, ortancaSure: orta, sureler: olcum.sureler, yanki: olcum.yanki, liste }) });
}

$('sinavac').onclick = () => {
  sinav = { i: 0, liste: [] };
  Object.assign(olcum, { sureler: [], yanki: 0 });
  $('sonuc').textContent = 'Cümleyi okuyun, yanıtı bekleyin, sonra sıradakini okuyun.';
  $('sinav').hidden = false;
  $('sinavac').hidden = true;
  sinavGoster();
  ac();
};
$('atla').onclick = () => {
  if (uyanma) return uyanmaIsle(false);
  sinav.liste.push({ beklenen: CUMLELER[sinav.i], duyulan: '', dogru: false, puan: 0 });
  if (++sinav.i < CUMLELER.length) sinavGoster();
  else sinavBitir();
};
$('bitir').onclick = () => (uyanma ? uyanmaBitir() : sinavBitir());

// -- uyandırma sözü --------------------------------------------------------------------

const UYANMA_ADET = 10;

/** Duyduğunu belli eden kısa, alçak ses. */
function cin() {
  const c = acik?.cikis;
  if (!c) return;
  const [o, g, t] = [c.createOscillator(), c.createGain(), c.currentTime];
  o.frequency.setValueAtTime(660, t);
  o.frequency.setValueAtTime(990, t + 0.07);
  g.gain.setValueAtTime(0.0001, t);
  g.gain.exponentialRampToValueAtTime(0.09, t + 0.015);
  g.gain.exponentialRampToValueAtTime(0.0001, t + 0.2);
  o.connect(g).connect(c.destination);
  o.start(t);
  o.stop(t + 0.22);
}

function uyandirmaUygula(yeni) {
  $('uyandirma').checked = yeni;
  $('uyantest').hidden = !yeni;
  if (yeni === uyandirma) return;
  uyandirma = yeni;
  if (acik && !yeni && uyuyor()) kapat();
  else if (acik) komut({ tur: 'bekleme', acik: yeni });
  else if (yeni) ac(true);
  durum(document.body.dataset.durum);
}
$('uyandirma').onchange = async () => {
  const yeni = $('uyandirma').checked;
  await fetch('/ayar', { method: 'POST', body: JSON.stringify({ uyandirma: yeni ? 'acik' : 'kapali' }) });
  uyandirmaUygula(yeni);
};

function uyanmaGoster() {
  $('ilerleme').textContent = `Deneme ${uyanma.i + 1} / ${UYANMA_ADET} · duyulan ${uyanma.duyulan}`;
  $('cumle').textContent = '“Asistan” deyin';
}

function uyanmaIsle(duyuldu) {
  uyanma.duyulan += duyuldu;
  $('sonuc').textContent = duyuldu ? 'Duydum. Bir daha söyleyin.' : 'Kaydettim. Bir daha söyleyin.';
  if (++uyanma.i < UYANMA_ADET) uyanmaGoster();
  else uyanmaBitir();
}

function uyanmaBitir() {
  const { i, duyulan } = uyanma;
  uyanma = null;
  $('sinav').hidden = true;
  $('sinavac').hidden = false;
  $('atla').textContent = 'Bu cümleyi atla';
  komut({ tur: 'deneme', acik: false });
  if (!i) return;
  bilgi(`Uyandırma testi bitti: ${i} denemenin ${duyulan} tanesinde duydum.`);
  fetch('/sinav', { method: 'POST', body: JSON.stringify({ tur: 'uyandirma', tarih: new Date().toISOString(), duyulan, toplam: i }) });
}

$('uyantest').onclick = () => {
  if (!acik || sinav) return;
  uyanma = { i: 0, duyulan: 0 };
  komut({ tur: 'deneme', acik: true });
  komut({ tur: 'uyu' });
  $('sonuc').textContent = 'Farklı hızda ve uzaklıktan söyleyin. İki saniyede ses gelmezse “Duymadı”ya basın.';
  $('atla').textContent = 'Duymadı';
  $('sinav').hidden = false;
  $('sinavac').hidden = true;
  uyanmaGoster();
};

// -- hatırlatıcılar ve alarmlar --------------------------------------------------------

let calan = [];
let zil = 0;
let kalan = 0; // zilin kaç kez daha vuracağı

const zamani = (h) => h.zaman + (h.tekrar ? ` (${h.tekrar})` : '');

function kuruluGoster(liste) {
  $('kuruluac').textContent = `Hatırlatıcılar${liste.length ? ` (${liste.length})` : ''}`;
  $('kurulubos').hidden = liste.length > 0;
  $('kurulular').replaceChildren(
    ...liste.map((h) => {
      const [li, yazi, sil] = ['li', 'span', 'button'].map((ad) => document.createElement(ad));
      yazi.textContent = h.metin;
      yazi.append(Object.assign(document.createElement('small'), { textContent: zamani(h) }));
      Object.assign(sil, { className: 'ikincil', textContent: 'Sil', onclick: () => fetch('/hatirlatici', { method: 'POST', body: JSON.stringify({ no: h.no, islem: 'sil' }) }) });
      sil.setAttribute('aria-label', `Sil: ${h.metin}, ${zamani(h)}`);
      li.append(yazi, sil);
      return li;
    }),
  );
}
$('kuruluac').onclick = () => $('kurulukutu').showModal();
$('kurulukapat').onclick = () => $('kurulukutu').close();

function hatirlaticilar(liste) {
  const bekleyen = liste.filter((h) => !h.caliyor);
  $('siradaki').textContent = bekleyen.length ? `Sıradaki ${bekleyen[0].alarm ? 'alarm' : 'hatırlatıcı'}: ${zamani(bekleyen[0])}, ${bekleyen[0].metin}${bekleyen.length > 1 ? ` (${bekleyen.length - 1} tane daha)` : ''}` : '';
  kuruluGoster(bekleyen);
  const yeni = liste.filter((h) => h.caliyor && !calan.some((c) => c.no === h.no && c.an === h.an)); // kapatılmayan tekrarlayan, sonraki zamanında yeniden çalar
  calan = liste.filter((h) => h.caliyor);
  if (!calan.some((h) => h.alarm && !h.gecikti) && kalan > 2) kalan = 0; // alarm susturuldu, yanında çalan hatırlatma duruyor
  if (!kalan) clearInterval(zil);
  if (!calan.length) {
    clearInterval(zil);
    kalan = 0;
    speechSynthesis.cancel();
    sagir = false;
    $('hatirlatma').close();
    return;
  }
  $('hatirlatmabaslik').textContent = calan.some((h) => h.gecikti) ? 'Kaçırılan hatırlatma' : calan.some((h) => h.alarm) ? 'Alarm' : 'Hatırlatma';
  $('calan').textContent = calan.map((h) => (h.gecikti ? `${h.metin} (${h.zaman})` : h.metin)).join('\n');
  if (!$('hatirlatma').open) $('hatirlatma').showModal();
  if (yeni.length) zilCal(yeni);
}

function zilCal(yeni) {
  const ses = new AudioContext();
  kalan = Math.max(kalan, yeni.some((h) => h.alarm && !h.gecikti) ? 40 : 2); // alarm yaklaşık bir dakika çalar; araya giren hatırlatma onu kısaltmaz
  const vur = () => {
    [880, 1175].forEach((hz, i) => {
      const [o, g, t] = [ses.createOscillator(), ses.createGain(), ses.currentTime + i * 0.18];
      o.frequency.value = hz;
      g.gain.setValueAtTime(0.0001, t);
      g.gain.exponentialRampToValueAtTime(0.35, t + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t + 0.6);
      o.connect(g).connect(ses.destination);
      o.start(t);
      o.stop(t + 0.65);
    });
    if (--kalan <= 0) clearInterval(zil);
  };
  clearInterval(zil);
  vur();
  zil = setInterval(vur, 1500);
  setTimeout(() => calan.length && soyle(`Efendim, ${yeni.map((h) => h.metin).join('. ')}`), 1600);
}

function soyle(metin) {
  const soz = new SpeechSynthesisUtterance(metin);
  soz.lang = 'tr-TR';
  soz.voice = speechSynthesis.getVoices().find((s) => s.lang.startsWith('tr')) ?? null;
  soz.onstart = () => (sagir = true);
  soz.onend = soz.onerror = () => (sagir = false);
  speechSynthesis.speak(soz);
}

const hatirlatmaIslem = (islem) => Promise.all(calan.map(({ no }) => fetch('/hatirlatici', { method: 'POST', body: JSON.stringify({ no, islem }) })));
$('tamam').onclick = () => hatirlatmaIslem('kapat');
$('ertele').onclick = () => hatirlatmaIslem('ertele');
$('hatirlatma').oncancel = (e) => {
  e.preventDefault(); // Esc de "Tamam" sayılır
  hatirlatmaIslem('kapat');
};

// -- onay ve hafıza ---------------------------------------------------------------------

let onayNo = null;

function onayGoster(onay) {
  if (onay?.no === onayNo) return;
  onayNo = onay?.no ?? null;
  if (!onay) return $('onay').close();
  $('onayozet').textContent = onay.ozet;
  $('onayla').textContent = onay.dugme;
  if (!$('onay').open) $('onay').showModal();
}

function onaySonucu(s) {
  const duran = [...(s.kapanmadi ?? []), ...(s.yonetici_penceresi ?? [])];
  if (duran.length) return `Kapanmadı: ${duran.join(', ')}.`;
  if (s.silindi) return `Silindi: ${s.silindi}. ${s.not}`;
  if (s.unutuldu) return `Unutuldu: ${s.unutuldu}.`;
  return s.hata ?? s.yapilmadi ?? s.iptal ?? (s.acildi === 'belirsiz' ? 'Açılıp açılmadığı görülemedi.' : 'Yapıldı.');
}

async function onayKarar(kabul) {
  if (onayNo === null) return;
  const r = await fetch('/onay', { method: 'POST', body: JSON.stringify({ no: onayNo, kabul }) });
  bilgi(onaySonucu(await r.json()));
}
$('onayla').onclick = () => onayKarar(true);
$('vazgec').onclick = () => onayKarar(false);
$('onay').oncancel = (e) => {
  e.preventDefault();
  onayKarar(false);
};

function hafizaGoster(liste) {
  const oneri = liste.filter((h) => h.tur === 'oneri').length;
  const sayi = [liste.length - oneri || '', oneri ? `${oneri} öneri` : ''].filter(Boolean).join(', ');
  $('hafizaac').textContent = `Hakkımda bildiklerin${sayi && ` (${sayi})`}`;
  $('hafizabos').hidden = liste.length > 0;
  const dugme = (h, yazi, istek) => {
    const d = Object.assign(document.createElement('button'), { className: 'ikincil', textContent: yazi, onclick: () => fetch('/hafiza', { method: 'POST', body: JSON.stringify({ no: h.no, ...istek }) }) });
    d.setAttribute('aria-label', `${yazi}: ${h.bilgi}`);
    return d;
  };
  for (const [yer, tur] of [['oneriler', 'oneri'], ['tercihler', 'kural'], ['bilinenler', 'bilgi']]) {
    const buTur = liste.filter((h) => h.tur === tur);
    $(yer).parentElement.hidden = !buTur.length;
    $(yer).replaceChildren(
      ...buTur.map((h) => {
        const li = document.createElement('li');
        li.append(Object.assign(document.createElement('span'), { textContent: h.bilgi }), ...(tur === 'oneri' ? [dugme(h, 'Hep böyle yap', { kabul: true })] : []), dugme(h, 'Sil'));
        return li;
      }),
    );
  }
}
$('ogrenme').onchange = () => fetch('/ayar', { method: 'POST', body: JSON.stringify({ ogrenme: $('ogrenme').checked ? 'acik' : 'kapali' }) });
$('hafizaac').onclick = () => $('hafizakutu').showModal();
$('hafizakapat').onclick = () => $('hafizakutu').close();

// -- ekranı kullanma izni ---------------------------------------------------------------

const ekranAyarla = (acik) => fetch('/ayar', { method: 'POST', body: JSON.stringify({ ekran: acik ? 'acik' : 'kapali' }) });
$('ekran').onchange = () => {
  if (!$('ekran').checked) return ekranAyarla(false);
  $('ekran').checked = false; // izin verilene kadar kapalı görünsün
  $('ekrankutu').showModal();
};
$('ekranvazgec').onclick = () => $('ekrankutu').close();
$('ekranizin').onclick = async () => {
  await ekranAyarla(true);
  $('ekran').checked = true;
  $('ekrankutu').close();
};

// -- telefon ----------------------------------------------------------------------------

let telefonda = null; // Asistan'ı şu an kullanan telefonun adı
let telefonSayisi = null;
let kodSayaci = 0;

function telefonGoster({ liste, bagli }) {
  $('telefonac').textContent = liste.length ? `Telefon (${liste.length})` : 'Telefon bağla';
  $('telefonda').hidden = !bagli;
  $('telefonda').textContent = bagli ? `Şu an telefondan kullanılıyor: ${bagli}. Buradan konuşmak için düğmeye basın.` : '';
  $('telefonbos').hidden = liste.length > 0;
  $('telefonlar').replaceChildren(
    ...liste.map((t) => {
      const [li, sil] = [document.createElement('li'), document.createElement('button')];
      Object.assign(sil, { className: 'ikincil', textContent: 'Kaldır', onclick: () => fetch('/telefon', { method: 'POST', body: JSON.stringify({ islem: 'sil', no: t.no }) }) });
      sil.setAttribute('aria-label', `Kaldır: ${t.ad}`);
      li.append(`${t.ad} (${t.eklendi})`, sil);
      return li;
    }),
  );
  if (telefonSayisi !== null && liste.length > telefonSayisi) kodBitir('Telefon eşleşti.');
  telefonSayisi = liste.length;
  const birakti = telefonda && !bagli;
  telefonda = bagli;
  if (birakti && uyandirma && !acik) ac(true);
}

function kodBitir(metin) {
  clearInterval(kodSayaci);
  $('telefonkod').hidden = true;
  $('telefonbilgi').textContent = metin;
}

$('telefonac').onclick = () => {
  kodBitir('');
  $('telefonkutu').showModal();
};
$('telefonkapat').onclick = () => $('telefonkutu').close();
$('kodal').onclick = async () => {
  $('kodal').disabled = true;
  kodBitir('Hazırlanıyor…');
  try {
    const s = await (await fetch('/telefon', { method: 'POST', body: JSON.stringify({ islem: 'kod' }) })).json();
    if (s.hata) kodBitir(s.hata);
    else {
      $('telefonadres').textContent = s.adres;
      $('kod').textContent = `${s.kod.slice(0, 3)} ${s.kod.slice(3)}`;
      $('telefonkod').hidden = false;
      const son = performance.now() + s.sure * 1000;
      const say = () => {
        const kalan = Math.max(0, Math.ceil((son - performance.now()) / 1000));
        $('telefonbilgi').textContent = `Kod ${Math.floor(kalan / 60)}:${String(kalan % 60).padStart(2, '0')} daha geçerli.`;
        if (!kalan) kodBitir('Kodun süresi doldu.');
      };
      say();
      kodSayaci = setInterval(say, 1000);
    }
  } catch {
    kodBitir('Asistan programına ulaşılamadı.');
  }
  $('kodal').disabled = false;
};

// -- düğmeler, ayarlar, anahtar --------------------------------------------------------

function degistir() {
  if (uyanma) uyanmaBitir();
  if (!acik) ac();
  else if (uyuyor()) {
    komut({ tur: 'uyan' });
    ilkParca = true;
    durum('baglaniyor');
  } else if (uyandirma) {
    sustur();
    komut({ tur: 'uyu' });
  } else kapat();
}
$('dugme').onclick = degistir;
addEventListener('keydown', (e) => {
  if (e.code !== 'Space' || e.repeat || document.querySelector('dialog[open]') || /^(INPUT|SELECT|BUTTON|A)$/.test(document.activeElement?.tagName) && document.activeElement !== $('dugme')) return;
  e.preventDefault();
  degistir();
});
$('dugme').addEventListener('keyup', (e) => e.code === 'Space' && e.preventDefault()); // Boşluk iki kez saymasın

async function ayarla(alan) {
  await fetch('/ayar', { method: 'POST', body: JSON.stringify({ [alan]: $(alan).value }) });
  if (acik && !uyuyor()) {
    kapat();
    ac(); // yeni ses hemen duyulsun
  }
}
$('ses').onchange = () => ayarla('ses');
$('tempo').onchange = () => ayarla('tempo');
$('anahtarac').onclick = () => $('anahtarkutu').showModal();
function anahtarSor() {
  $('anahtarkutu').showModal();
  goster();
}
$('tamamenkapat').onclick = () => {
  if (!$('siradaki').textContent || confirm('Kurulu hatırlatıcılar, Asistan yeniden açılana kadar çalmaz. Yine de kapatılsın mı?')) fetch('/kapat', { method: 'POST' });
};
$('anahtarform').onsubmit = async (e) => {
  e.preventDefault();
  $('kaydet').disabled = true;
  $('anahtarhata').textContent = 'Deneniyor…';
  try {
    const r = await fetch('/anahtar', { method: 'POST', body: JSON.stringify({ anahtar: $('anahtar').value }) });
    const { hata } = await r.json();
    $('anahtarhata').textContent = hata ?? '';
    if (!hata) {
      $('anahtarkutu').close();
      $('hata').textContent = '';
      bilgi('Anahtar kaydedildi. Konuşmaya başlayabilirsiniz.');
    }
  } catch {
    $('anahtarhata').textContent = 'Asistan programına ulaşılamadı. Asistan kısayolundan yeniden açın.';
  }
  $('anahtar').value = '';
  $('kaydet').disabled = false;
};

const d = await (await fetch('/durum')).json();
kisayol = d.kisayol;
for (const [ad, tanim] of Object.entries(d.sesler)) $('ses').add(new Option(`${ad} (${tanim})`, ad, false, ad === d.ayar.ses));
for (const t of d.tempolar) $('tempo').add(new Option(TEMPO_ADI[t], t, false, t === d.ayar.tempo));
uykuMs = d.uyku_sn * 1000;
durum('kapali');
$('uyandirma').disabled = !d.uyandirma_var;
$('ekran').checked = d.ayar.ekran === 'acik';
$('ogrenme').checked = d.ayar.ogrenme === 'acik';
if (!d.anahtar) anahtarSor();
else if (d.uyandirma_var) uyandirmaUygula(d.ayar.uyandirma === 'acik');
const olaylar = new EventSource('/olaylar');
// Program durduysa görünmeyen bir pencere arkada kalmasın
let kopuk = 0;
olaylar.onerror = () => {
  kopuk ||= Date.now();
  if (olaylar.readyState === EventSource.CLOSED) fetch('/durum'); // bağlantı kopmadı, sunucu reddetti
};
olaylar.onopen = () => (kopuk = 0);
setInterval(() => kopuk && Date.now() - kopuk > 20_000 && close(), 2000);
olaylar.onmessage = (m) => {
  const o = JSON.parse(m.data);
  if (o.tur === 'mikrofon') degistir();
  else if (o.tur === 'hatirlaticilar') hatirlaticilar(o.liste);
  else if (o.tur === 'hafiza') hafizaGoster(o.liste);
  else if (o.tur === 'onay') onayGoster(o.onay);
  else if (o.tur === 'telefon') telefonGoster(o);
  else if (o.tur === 'ayar') $('ekran').checked = o.ayar.ekran === 'acik';
};
