using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

struct OrbColor {
 public float R, G, B;
 public OrbColor(float r, float g, float b) { R = r; G = g; B = b; }
 public static OrbColor FromHex(string hex) {
  var c = (Color)ColorConverter.ConvertFromString(hex);
  return new OrbColor(c.R / 255f, c.G / 255f, c.B / 255f);
 }
 public static OrbColor Lerp(OrbColor a, OrbColor b, float t) {
  if (t <= 0f) return a;
  if (t >= 1f) return b;
  return new OrbColor(a.R + (b.R - a.R) * t, a.G + (b.G - a.G) * t, a.B + (b.B - a.B) * t);
 }
}

struct Particle3D {
 public float Ux, Uy, Uz;
 public float BandWeight;
 public float Phase;
 public float Speed;
 public float Size;
 public float Bright;
 public byte Tone; // 0 = aqua, 1 = ice-blue, 2 = white highlight
}

sealed class AuroraOrbEngine {
 const int MaxParticles = 7200;
 const int SpectrumBars = 72;

 int bmpW, bmpH;
 WriteableBitmap orbBmp;
 byte[] pixelBytes;

 int heroW, heroH;
 WriteableBitmap heroBmp;
 byte[] heroBytes;

 int waveW, waveH;
 WriteableBitmap waveBmp;
 byte[] waveBytes;

 readonly Particle3D[] particles = new Particle3D[MaxParticles];
 readonly float[] waveBands = new float[SpectrumBars];
 readonly float[] targetBands = new float[SpectrumBars];

 OrbColor curPrimary = OrbColor.FromHex("#8BE9FF");
 OrbColor curAqua = OrbColor.FromHex("#00E5FF");
 OrbColor curDeep = OrbColor.FromHex("#071A2D");
 OrbColor musicPrimary = OrbColor.FromHex("#00E5FF");
 OrbColor musicAqua = OrbColor.FromHex("#00F5D4");
 bool hasMusicPalette = false;

 double phaseT = 0.0;
 double curSpeed = 1.0;
 double curBrightness = 1.0;
 double curSpread = 1.0;
 double curConverge = 0.0;
 double smoothAmp = 0.0;
 double wakePulseT = -1.0;
 double startupProgress = 1.0;
 bool startupActive = false;

 readonly Stopwatch frameWatch = Stopwatch.StartNew();
 double lastStepSec = 0.0;

 public int ActiveParticleCount = 5400;
 public double GlowIntensity = 0.95;
 public double AnimIntensity = 1.0;
 public string AccentHex = "#00E5FF";
 public bool AdaptiveColors = true;
 public bool MusicVizEnabled = true;

 public BitmapSource OrbBitmap { get { return orbBmp; } }
 public BitmapSource HeroRibbonBitmap { get { return heroBmp; } }
 public BitmapSource WaveBitmap { get { return waveBmp; } }

 public AuroraOrbEngine() {
  InitParticles();
  ResizeOrb(320, 320);
  ResizeHero(540, 260);
  ResizeWave(420, 74);
 }

 static double RadicalInverse(int n, int b) {
  double res = 0.0, f = 1.0 / b;
  int i = n;
  while (i > 0) {
   res += f * (i % b);
   i /= b;
   f /= b;
  }
  return res;
 }

 void InitParticles() {
  // Low-discrepancy Halton sequence across base-2 & base-3 so ANY particleCap prefix [0..count)
  // fills the full 360-degree sphere uniformly with zero empty hemispheres!
  var rng = new Random(5309);
  for (int i = 0; i < MaxParticles; i++) {
   double u = RadicalInverse(i + 1, 2);
   double v = RadicalInverse(i + 1, 3);
   double y = 1.0 - 2.0 * u;
   double phi = v * Math.PI * 2.0;

   // Concentrate ~70% on crisp outer spherical shell, ~30% in sculpted inner swirling nebula shells
   double shellR = (i % 10 < 7)
    ? (0.91 + 0.095 * (rng.NextDouble() - 0.35))
    : (0.42 + 0.50 * Math.Pow(rng.NextDouble(), 0.72));
   double jPhi = phi + (rng.NextDouble() - 0.5) * 0.18;
   double jY = Math.Max(-1.0, Math.Min(1.0, y + (rng.NextDouble() - 0.5) * 0.05));
   double jRad = Math.Sqrt(Math.Max(0.0, 1.0 - jY * jY));

   particles[i].Ux = (float)(Math.Cos(jPhi) * jRad * shellR);
   particles[i].Uy = (float)(jY * shellR);
   particles[i].Uz = (float)(Math.Sin(jPhi) * jRad * shellR);

   // Sculpted diagonal plasma currents matching Reference Image 3
   double wave1 = Math.Exp(-Math.Pow((jY * 0.78 + Math.Sin(jPhi * 1.4) * 0.42), 2.0) * 5.2);
   double wave2 = Math.Exp(-Math.Pow((jY * 0.64 - Math.Cos(jPhi * 1.15 + 0.7) * 0.40), 2.0) * 6.0);
   particles[i].BandWeight = (float)Math.Min(1.0, 0.32 + 0.68 * Math.Max(wave1, wave2));
   particles[i].Phase = (float)(rng.NextDouble() * Math.PI * 2.0);
   particles[i].Speed = (float)(0.55 + rng.NextDouble() * 0.90);
   particles[i].Size = (float)(0.70 + Math.Pow(rng.NextDouble(), 2.2) * 1.15);
   particles[i].Bright = (float)(0.42 + 0.58 * Math.Pow(rng.NextDouble(), 1.1));
   int t = rng.Next(100);
   particles[i].Tone = (byte)(t < 52 ? 0 : t < 82 ? 1 : 2);
  }
 }

 public bool ResizeOrb(int width, int height) {
  int w = Math.Max(64, width), h = Math.Max(64, height);
  if (bmpW == w && bmpH == h && orbBmp != null) return false;
  bmpW = w; bmpH = h;
  pixelBytes = new byte[w * h * 4];
  orbBmp = new WriteableBitmap(w, h, 96, 96, PixelFormats.Pbgra32, null);
  return true;
 }

 public void ResizeHero(int width, int height) {
  int w = Math.Max(120, width), h = Math.Max(80, height);
  if (heroW == w && heroH == h && heroBmp != null) return;
  heroW = w; heroH = h;
  heroBytes = new byte[w * h * 4];
  heroBmp = new WriteableBitmap(w, h, 96, 96, PixelFormats.Pbgra32, null);
 }

 public void ResizeWave(int width, int height) {
  int w = Math.Max(120, width), h = Math.Max(32, height);
  if (waveW == w && waveH == h && waveBmp != null) return;
  waveW = w; waveH = h;
  waveBytes = new byte[w * h * 4];
  waveBmp = new WriteableBitmap(w, h, 96, 96, PixelFormats.Pbgra32, null);
 }

 public void StartAssembly() {
  startupActive = true;
  startupProgress = 0.0;
 }

 public void SetStartupProgress(double p) {
  startupProgress = Math.Max(0.0, Math.Min(1.0, p));
  if (startupProgress >= 1.0) startupActive = false;
 }

 public void TriggerWakePulse() {
  wakePulseT = 0.0;
 }

 public void SetMusicPalette(Color primary, Color secondary) {
  musicPrimary = new OrbColor(primary.R / 255f, primary.G / 255f, primary.B / 255f);
  musicAqua = new OrbColor(secondary.R / 255f, secondary.G / 255f, secondary.B / 255f);
  hasMusicPalette = true;
 }

 public void ClearMusicPalette() {
  hasMusicPalette = false;
 }

 public void PushAudioBands(float[] incoming, double scalarLevel) {
  double lvl = Math.Max(0.0, Math.Min(1.0, scalarLevel));
  if (incoming != null && incoming.Length > 0) {
   int n = incoming.Length;
   for (int i = 0; i < SpectrumBars; i++) {
    double norm = Math.Abs((i - (SpectrumBars - 1) * 0.5) / ((SpectrumBars - 1) * 0.5));
    int src = Math.Min(n - 1, (int)(norm * (n - 1)));
    double v = Math.Max(0.0, Math.Min(1.0, incoming[src]));
    targetBands[i] = (float)Math.Max(v, lvl * Math.Exp(-norm * norm * 2.0) * 0.62);
   }
  } else {
   for (int i = 0; i < SpectrumBars; i++) {
    double norm = (i - (SpectrumBars - 1) * 0.5) / ((SpectrumBars - 1) * 0.5);
    double env = Math.Exp(-norm * norm * 2.8);
    double mod = 0.62 + 0.38 * Math.Sin(i * 0.62 + phaseT * 6.5) * Math.Cos(i * 0.29 - phaseT * 4.1);
    targetBands[i] = (float)(lvl * env * mod);
   }
  }
 }

 public void StepAndRender(string state, double audioLevel, bool renderHero, bool renderWave, bool compactMode, int particleCap) {
  double now = frameWatch.Elapsed.TotalSeconds;
  double dt = lastStepSec <= 0 ? 0.033 : Math.Max(0.005, Math.Min(0.08, now - lastStepSec));
  lastStepSec = now;

  if (startupActive) {
   startupProgress = Math.Min(1.0, startupProgress + dt / 1.55);
   if (startupProgress >= 1.0) startupActive = false;
  }
  if (wakePulseT >= 0.0) {
   wakePulseT += dt * 1.45;
   if (wakePulseT > 1.0) wakePulseT = -1.0;
  }

  double targetAmp = Math.Max(0.0, Math.Min(1.0, audioLevel));
  smoothAmp += (targetAmp - smoothAmp) * (targetAmp > smoothAmp ? 0.50 : 0.16);

  OrbColor tgtP = OrbColor.FromHex(AccentHex);
  OrbColor tgtA = OrbColor.FromHex("#00F5D4");
  OrbColor tgtD = OrbColor.FromHex("#071A2D");
  double tgtSpeed = 0.85, tgtBright = 0.95, tgtSpread = 1.0, tgtConv = 0.0;

  string st = (state ?? "idle").ToLowerInvariant();
  if (!AdaptiveColors && st != "error" && st != "muted" && st != "disconnected") {
   st = "idle";
  }

  if (st == "idle") {
   tgtP = OrbColor.FromHex("#8BE9FF");
   tgtA = OrbColor.Lerp(OrbColor.FromHex(AccentHex), OrbColor.FromHex("#00E5FF"), 0.58f);
   tgtD = OrbColor.FromHex("#071A2D");
   tgtSpeed = 0.55; tgtBright = 0.92; tgtSpread = 0.985 + 0.014 * Math.Sin(phaseT * 1.1);
  } else if (st == "wake" || st == "wake_detected") {
   tgtP = OrbColor.FromHex("#F5FAFF");
   tgtA = OrbColor.FromHex("#00E5FF");
   tgtD = OrbColor.FromHex("#09375A");
   tgtSpeed = 1.55; tgtBright = 1.32; tgtSpread = 1.06;
  } else if (st == "listening") {
   tgtP = OrbColor.FromHex("#8BE9FF");
   tgtA = OrbColor.FromHex("#00E5FF");
   tgtD = OrbColor.FromHex("#072D4A");
   tgtSpeed = 1.25 + smoothAmp * 0.7; tgtBright = 1.12 + smoothAmp * 0.34; tgtSpread = 1.01 + smoothAmp * 0.08;
  } else if (st == "thinking") {
   tgtP = OrbColor.FromHex("#D8B4FE");
   tgtA = OrbColor.FromHex("#A78BFA");
   tgtD = OrbColor.FromHex("#1F1042");
   tgtSpeed = 2.0; tgtBright = 1.18; tgtSpread = 0.96; tgtConv = 0.24;
  } else if (st == "speaking") {
   tgtP = OrbColor.FromHex("#A5FFF2");
   tgtA = OrbColor.FromHex("#00F5D4");
   tgtD = OrbColor.FromHex("#062D38");
   tgtSpeed = 1.35 + smoothAmp * 0.85; tgtBright = 1.08 + smoothAmp * 0.36; tgtSpread = 1.0 + smoothAmp * 0.09;
  } else if (st == "executing") {
   tgtP = OrbColor.FromHex("#FFE0A3");
   tgtA = OrbColor.FromHex("#FFB347");
   tgtD = OrbColor.FromHex("#2E1906");
   tgtSpeed = 1.70; tgtBright = 1.15; tgtSpread = 1.02; tgtConv = 0.10;
  } else if (st == "music") {
   if (MusicVizEnabled && hasMusicPalette) {
    tgtP = OrbColor.Lerp(OrbColor.FromHex("#8BE9FF"), musicPrimary, 0.58f);
    tgtA = OrbColor.Lerp(OrbColor.FromHex("#00F5D4"), musicAqua, 0.65f);
   } else {
    tgtP = OrbColor.FromHex("#8BE9FF");
    tgtA = OrbColor.FromHex("#00E5FF");
   }
   tgtD = OrbColor.FromHex("#071D32");
   tgtSpeed = 0.95 + smoothAmp * 0.55; tgtBright = 1.0 + smoothAmp * 0.24; tgtSpread = 0.995 + smoothAmp * 0.05;
  } else if (st == "muted") {
   tgtP = OrbColor.FromHex("#CBD5E1");
   tgtA = OrbColor.FromHex("#94A3B8");
   tgtD = OrbColor.FromHex("#111927");
   tgtSpeed = 0.22; tgtBright = 0.55; tgtSpread = 0.95;
  } else if (st == "error") {
   tgtP = OrbColor.FromHex("#FFB4BE");
   tgtA = OrbColor.FromHex("#FF667A");
   tgtD = OrbColor.FromHex("#310C15");
   tgtSpeed = 0.72; tgtBright = 0.98; tgtSpread = 0.97 + 0.014 * Math.Sin(phaseT * 2.5);
  } else {
   tgtP = OrbColor.FromHex("#94A3B8");
   tgtA = OrbColor.FromHex("#475569");
   tgtD = OrbColor.FromHex("#0B1320");
   tgtSpeed = 0.18; tgtBright = 0.42; tgtSpread = 0.94;
  }

  float cRate = (float)Math.Min(1.0, dt * 5.2);
  curPrimary = OrbColor.Lerp(curPrimary, tgtP, cRate);
  curAqua = OrbColor.Lerp(curAqua, tgtA, cRate);
  curDeep = OrbColor.Lerp(curDeep, tgtD, cRate);

  double mRate = Math.Min(1.0, dt * 6.0);
  curSpeed += (tgtSpeed - curSpeed) * mRate;
  curBrightness += (tgtBright - curBrightness) * mRate;
  curSpread += (tgtSpread - curSpread) * mRate;
  curConverge += (tgtConv - curConverge) * mRate;

  phaseT += dt * curSpeed * Math.Max(0.15, AnimIntensity);

  double idleFloor = (st == "listening" || st == "speaking" || st == "music") ? Math.Max(smoothAmp * 0.22, 0.025) : 0.0;
  for (int i = 0; i < SpectrumBars; i++) {
   double tgt = Math.Max(targetBands[i], idleFloor * Math.Sin(i * 0.42 + phaseT * 3.0) * Math.Sin(i * 0.42 + phaseT * 3.0));
   float rate = tgt > waveBands[i] ? 0.50f : 0.18f;
   waveBands[i] += (float)((tgt - waveBands[i]) * rate);
   targetBands[i] *= 0.86f;
  }

  int count = Math.Max(800, Math.Min(ActiveParticleCount, particleCap));
  RenderOrbBitmap(count, compactMode, st == "executing");
  if (renderHero) RenderHeroRibbons();
  if (renderWave) RenderWaveform();
 }

 unsafe void RenderOrbBitmap(int count, bool compactMode, bool directionalExec) {
  int w = bmpW, h = bmpH;
  Array.Clear(pixelBytes, 0, pixelBytes.Length);
  double cx = w * 0.5, cy = h * 0.5;
  double baseR = Math.Min(w, h) * (compactMode ? 0.355 : 0.382);

  double bootEase = startupActive ? (1.0 - Math.Pow(1.0 - startupProgress, 3.0)) : 1.0;
  double sphereScale = (0.14 + 0.86 * bootEase) * curSpread;
  double rPx = baseR * sphereScale;
  double gFactor = Math.Max(0.35, Math.Min(1.35, GlowIntensity)) * curBrightness;

  fixed (byte* pBuf = pixelBytes) {
   int* pInt = (int*)pBuf;

   // Layer 1 & 4: Dark translucent sphere core + soft outer bloom + caustic rim light
   double maxHaloR = rPx * 1.44;
   int x0 = Math.Max(0, (int)Math.Floor(cx - maxHaloR));
   int x1 = Math.Min(w - 1, (int)Math.Ceiling(cx + maxHaloR));
   int y0 = Math.Max(0, (int)Math.Floor(cy - maxHaloR));
   int y1 = Math.Min(h - 1, (int)Math.Ceiling(cy + maxHaloR));
   double invR = 1.0 / Math.Max(1.0, rPx);

   float dr = curDeep.R, dg = curDeep.G, db = curDeep.B;
   float ar = curAqua.R, ag = curAqua.G, ab = curAqua.B;
   float pr = curPrimary.R, pg = curPrimary.G, pb = curPrimary.B;

   for (int py = y0; py <= y1; py++) {
    double dy = py - cy;
    int rowOff = py * w;
    for (int px = x0; px <= x1; px++) {
     double dx = px - cx;
     double dist = Math.Sqrt(dx * dx + dy * dy);
     double rn = dist * invR;
     if (rn >= 1.44) continue;

     float rr = 0f, gg = 0f, bb = 0f, aa = 0f;
     if (rn < 1.0) {
      double z = Math.Sqrt(Math.Max(0.0, 1.0 - rn * rn));
      double fresnel = Math.Pow(rn, 2.8);
      double rimGlow = Math.Exp(-Math.Pow((rn - 0.985) / 0.048, 2.0)) * 0.56 * gFactor;
      double upperCaustic = Math.Exp(-((dx / rPx + 0.30) * (dx / rPx + 0.30) * 5.0 + (dy / rPx + 0.38) * (dy / rPx + 0.38) * 6.0)) * 0.24 * gFactor;
      // Subtle lower-hemisphere cyan scatter matching the reference sphere
      double lowerScatter = Math.Exp(-Math.Pow((dy / rPx - 0.42) / 0.48, 2.0)) * z * 0.30 * gFactor;

      aa = (float)Math.Min(0.86, (0.42 + 0.22 * z + fresnel * 0.22) * (0.45 + 0.55 * bootEase));
      rr = (float)(dr * 0.85 + ar * (rimGlow * 0.65 + lowerScatter * 0.55 + upperCaustic * 0.45) + pr * (rimGlow * 0.35 + upperCaustic * 0.55));
      gg = (float)(dg * 0.92 + ag * (rimGlow * 0.65 + lowerScatter * 0.62 + upperCaustic * 0.45) + pg * (rimGlow * 0.35 + upperCaustic * 0.55));
      bb = (float)(db * 1.08 + ab * (rimGlow * 0.68 + lowerScatter * 0.72 + upperCaustic * 0.55) + pb * (rimGlow * 0.38 + upperCaustic * 0.60));
     } else {
      double outT = (rn - 1.0) / 0.44;
      double halo = Math.Exp(-outT * outT * 5.5) * 0.30 * gFactor * bootEase;
      aa = (float)halo;
      rr = ar * (float)halo * 1.05f;
      gg = ag * (float)halo * 1.08f;
      bb = ab * (float)halo * 1.12f;
     }
     if (wakePulseT >= 0.0) {
      double ringR = 0.74 + wakePulseT * 0.68;
      double pulseBand = Math.Exp(-Math.Pow((rn - ringR) / 0.055, 2.0)) * (1.0 - wakePulseT) * 0.62;
      rr += pr * (float)pulseBand; gg += pg * (float)pulseBand; bb += pb * (float)pulseBand;
      aa = Math.Min(1.0f, aa + (float)pulseBand * 0.75f);
     }
     byte ba = ClampB(aa * 255f);
     byte br = ClampB(rr * aa * 255f + rr * 52f);
     byte bg = ClampB(gg * aa * 255f + gg * 52f);
     byte bbh = ClampB(bb * aa * 255f + bb * 52f);
     if (br > ba) br = ba;
     if (bg > ba) bg = ba;
     if (bbh > ba) bbh = ba;
     pInt[rowOff + px] = (ba << 24) | (br << 16) | (bg << 8) | bbh;
    }
   }

   // Layer 3A (inside sphere): Silky flowing translucent luminous aurora waves across exact integer pixel columns
   double ribAlphaGate = startupActive ? Math.Max(0.0, (startupProgress - 0.22) / 0.78) : 1.0;
   if (ribAlphaGate > 0.02) {
    int pxStart = Math.Max(1, (int)Math.Ceiling(cx - rPx * 0.985));
    int pxEnd = Math.Min(w - 2, (int)Math.Floor(cx + rPx * 0.985));
    for (int wIdx = 0; wIdx < 2; wIdx++) {
     double tilt = wIdx == 0 ? 0.34 : -0.46;
     double amp = (0.26 + smoothAmp * 0.16) * (wIdx == 0 ? 1.0 : 0.82);
     double spd = phaseT * (wIdx == 0 ? 1.15 : -0.95);
     for (int pxInt = pxStart; pxInt <= pxEnd; pxInt++) {
      double u = (pxInt - cx) * invR;
      if (u <= -0.985 || u >= 0.985) continue;
      double maxY = Math.Sqrt(Math.Max(0.0, 1.0 - u * u)) * 0.96;
      if (maxY < 0.05) continue;
      double centerN = amp * Math.Sin(u * 2.7 + spd + wIdx * 1.8) + u * tilt;
      double bandThick = (0.13 + 0.06 * Math.Cos(u * 3.1 - spd)) * (1.0 - curConverge * 0.35);
      double edgeEnv = Math.Pow(1.0 - u * u, 0.45);

      int pyTop = (int)Math.Ceiling(cy - maxY * rPx);
      int pyBot = (int)Math.Floor(cy + maxY * rPx);
      int bandCenterPx = (int)(cy + centerN * rPx);
      int spanPx = Math.Max(4, (int)(bandThick * rPx * 2.6));
      int yS = Math.Max(pyTop, bandCenterPx - spanPx);
      int yE = Math.Min(pyBot, bandCenterPx + spanPx);

      for (int py = yS; py <= yE; py++) {
       double dyN = (py - cy) * invR - centerN;
       double dBand = Math.Abs(dyN) / Math.Max(0.04, bandThick);
       if (dBand > 2.4) continue;
       double sheet = Math.Exp(-dBand * dBand * 1.5);
       double ridge = Math.Exp(-Math.Pow(Math.Abs(dBand - 0.85) / 0.25, 2.0)) * 0.72;
       double lum = (sheet * 0.20 + ridge * 0.24) * edgeEnv * ribAlphaGate * gFactor;
       OrbColor rc = ridge > 0.25 ? OrbColor.Lerp(curPrimary, new OrbColor(0.96f, 0.99f, 1f), 0.35f) : curAqua;
       BlendAddPixel(pInt, w, pxInt, py, rc, lum);
      }
     }
    }
   }

   // Layer 2: 3D Particle Sphere with perspective projection & bright depth cues
   double yaw = phaseT * (directionalExec ? 0.85 : 0.36);
   double pitch = 0.24 + 0.12 * Math.Sin(phaseT * 0.29);
   double cosY = Math.Cos(yaw), sinY = Math.Sin(yaw);
   double cosP = Math.Cos(pitch), sinP = Math.Sin(pitch);
   double camDist = 2.85;

   for (int i = 0; i < count; i++) {
    var pt = particles[i];
    double sx = pt.Ux, sy = pt.Uy, sz = pt.Uz;

    double swirl = Math.Sin(pt.Phase + phaseT * pt.Speed * 1.05 + sy * 3.1) * 0.048;
    double rMod = 1.0 + swirl * (1.0 + smoothAmp * 1.2) - curConverge * 0.24 * pt.BandWeight;
    if (directionalExec) {
     rMod += 0.04 * Math.Sin(sx * 4.0 - phaseT * 5.0);
    }
    sx *= rMod; sy *= rMod; sz *= rMod;

    double rx = sx * cosY - sz * sinY;
    double rz0 = sx * sinY + sz * cosY;
    double ry = sy * cosP - rz0 * sinP;
    double rz = sy * sinP + rz0 * cosP;

    double persp = camDist / Math.Max(0.8, camDist - rz);
    double scrX = cx + rx * rPx * persp * 0.92;
    double scrY = cy + ry * rPx * persp * 0.92;

    int ix = (int)Math.Round(scrX), iy = (int)Math.Round(scrY);
    if (ix < 1 || ix >= w - 1 || iy < 1 || iy >= h - 1) continue;

    double depth01 = Math.Max(0.0, Math.Min(1.0, (rz + 1.02) * 0.50));
    double intensity = (0.16 + 0.98 * Math.Pow(depth01, 1.25)) * pt.Bright * pt.BandWeight * gFactor * bootEase;
    if (intensity < 0.05) continue;

    OrbColor col = pt.Tone == 0 ? curAqua : pt.Tone == 1 ? curPrimary : OrbColor.Lerp(curPrimary, new OrbColor(1f, 1f, 1f), 0.78f);
    double dotRadius = pt.Size * (0.55 + 0.55 * depth01) * (compactMode ? 0.68 : 0.88);
    AddSoftPoint(pInt, w, h, scrX, scrY, dotRadius, col, intensity * 0.86);
   }

   // Compact Mode subtle inner horizontal glowing waveform line inside the Orb (matching Ref Image 2)
   if (compactMode) {
    int barPts = 80;
    double span = rPx * 1.18;
    for (int i = 0; i < barPts; i++) {
     double u = i / (double)(barPts - 1);
     double nx = (u - 0.5) * 2.0;
     double env = Math.Exp(-nx * nx * 2.8);
     int bi = Math.Min(SpectrumBars - 1, (int)(u * (SpectrumBars - 1)));
     double amp = waveBands[bi] * 14.0 + (0.6 + smoothAmp * 3.5) * Math.Sin(nx * 6.0 + phaseT * 5.0) * 0.35;
     double wx = cx + nx * span * 0.5;
     double wy = cy + amp * 0.32;
     AddSoftPoint(pInt, w, h, wx, wy, 1.25, OrbColor.Lerp(curAqua, new OrbColor(1f, 1f, 1f), 0.68f), (0.50 + waveBands[bi] * 0.85) * env);
     if (waveBands[bi] > 0.04) {
      AddSoftPoint(pInt, w, h, wx, cy - Math.Abs(amp) * 0.45, 0.9, curAqua, waveBands[bi] * 0.55 * env);
      AddSoftPoint(pInt, w, h, wx, cy + Math.Abs(amp) * 0.45, 0.9, curAqua, waveBands[bi] * 0.55 * env);
     }
    }
   }
  }

  orbBmp.Lock();
  Marshal.Copy(pixelBytes, 0, orbBmp.BackBuffer, pixelBytes.Length);
  orbBmp.AddDirtyRect(new Int32Rect(0, 0, w, h));
  orbBmp.Unlock();
 }

 unsafe void RenderHeroRibbons() {
  int w = heroW, h = heroH;
  Array.Clear(heroBytes, 0, heroBytes.Length);
  double cy = h * 0.53;
  double gFactor = Math.Max(0.4, Math.Min(1.35, GlowIntensity)) * curBrightness;

  fixed (byte* pBuf = heroBytes) {
   int* pInt = (int*)pBuf;
   // Silky continuous horizontal aurora sheets flowing softly left/right across the Expanded hero panel (Ref Image 3)
   for (int band = 0; band < 2; band++) {
    double waveMul = band == 0 ? 1.0 : -0.85;
    double speedMul = band == 0 ? 0.90 : -1.15;
    for (int px = 2; px < w - 2; px++) {
     double u = px / (double)(w - 1);
     double edgeFade = Math.Pow(Math.Sin(u * Math.PI), 1.35);
     if (edgeFade < 0.02) continue;

     double centerY = cy
      + Math.Sin(u * 4.8 + phaseT * speedMul + band * 1.9) * (20.0 * waveMul)
      + Math.Cos(u * 7.6 - phaseT * 0.7 + band) * (7.0 + smoothAmp * 12.0);
     double thick = 16.0 + 9.0 * Math.Sin(u * 3.4 + phaseT * 0.6 + band * 2.1);

     int yS = Math.Max(1, (int)Math.Floor(centerY - thick * 2.3));
     int yE = Math.Min(h - 2, (int)Math.Ceiling(centerY + thick * 2.3));
     for (int py = yS; py <= yE; py++) {
      double d = Math.Abs(py - centerY) / Math.Max(4.0, thick);
      if (d > 2.3) continue;
      double sheet = Math.Exp(-d * d * 1.45);
      double edgeHighlight = Math.Exp(-Math.Pow(Math.Abs(d - 0.92) / 0.22, 2.0)) * 0.82;
      double lum = (sheet * 0.26 + edgeHighlight * 0.25) * edgeFade * gFactor;
      OrbColor col = edgeHighlight > 0.25 ? curPrimary : curAqua;
      BlendAddPixel(pInt, w, px, py, col, lum);
     }
    }
   }
  }
  heroBmp.Lock();
  Marshal.Copy(heroBytes, 0, heroBmp.BackBuffer, heroBytes.Length);
  heroBmp.AddDirtyRect(new Int32Rect(0, 0, w, h));
  heroBmp.Unlock();
 }

 unsafe void RenderWaveform() {
  int w = waveW, h = waveH;
  Array.Clear(waveBytes, 0, waveBytes.Length);
  double midY = h * 0.5;
  double maxBarH = h * 0.43;
  double gFactor = Math.Max(0.45, Math.Min(1.35, GlowIntensity));

  fixed (byte* pBuf = waveBytes) {
   int* pInt = (int*)pBuf;
   for (int x = 12; x < w - 12; x++) {
    double nx = (x - w * 0.5) / (w * 0.46);
    double fade = Math.Max(0.0, 1.0 - nx * nx);
    AddSoftPoint(pInt, w, h, x, midY, 0.9, curAqua, 0.34 * fade * gFactor);
   }

   int bars = SpectrumBars;
   double margin = 16.0;
   double usableW = w - margin * 2.0;
   double step = usableW / bars;
   for (int i = 0; i < bars; i++) {
    double u = (i + 0.5) / bars;
    double nx = (u - 0.5) * 2.0;
    double edgeFade = Math.Exp(-nx * nx * 2.05);
    double v = waveBands[i];
    double halfH = Math.Max(1.8, (0.045 + v * 0.955) * maxBarH * edgeFade);
    double bx = margin + (i + 0.5) * step;

    OrbColor barCol = v > 0.32 ? OrbColor.Lerp(curAqua, new OrbColor(0.97f, 0.995f, 1f), (float)Math.Min(0.90, (v - 0.25) * 1.15)) : OrbColor.Lerp(curAqua, curPrimary, 0.52f);
    double lum = (0.44 + v * 0.88) * edgeFade * gFactor;

    int yStart = Math.Max(1, (int)Math.Floor(midY - halfH));
    int yEnd = Math.Min(h - 2, (int)Math.Ceiling(midY + halfH));
    int ix0 = Math.Max(1, (int)Math.Floor(bx - 1.1));
    int ix1 = Math.Min(w - 2, (int)Math.Ceiling(bx + 1.1));
    for (int py = yStart; py <= yEnd; py++) {
     double yFrac = Math.Abs(py - midY) / Math.Max(1.0, halfH);
     double tipFade = 1.0 - Math.Pow(yFrac, 2.8) * 0.62;
     for (int px = ix0; px <= ix1; px++) {
      double dx = Math.Abs(px - bx);
      double wFall = Math.Max(0.0, 1.0 - dx * 0.72);
      BlendAddPixel(pInt, w, px, py, barCol, lum * tipFade * wFall);
     }
    }
   }
  }
  waveBmp.Lock();
  Marshal.Copy(waveBytes, 0, waveBmp.BackBuffer, waveBytes.Length);
  waveBmp.AddDirtyRect(new Int32Rect(0, 0, w, h));
  waveBmp.Unlock();
 }

 static unsafe void AddSoftPoint(int* pInt, int w, int h, double x, double y, double radius, OrbColor col, double lum) {
  int ix = (int)Math.Floor(x), iy = (int)Math.Floor(y);
  if (radius <= 0.85) {
   double fx = x - ix, fy = y - iy;
   BlendAddPixel(pInt, w, ix, iy, col, lum * (1.0 - fx) * (1.0 - fy));
   if (ix + 1 < w) BlendAddPixel(pInt, w, ix + 1, iy, col, lum * fx * (1.0 - fy));
   if (iy + 1 < h) BlendAddPixel(pInt, w, ix, iy + 1, col, lum * (1.0 - fx) * fy);
   if (ix + 1 < w && iy + 1 < h) BlendAddPixel(pInt, w, ix + 1, iy + 1, col, lum * fx * fy);
   return;
  }
  int span = radius > 1.55 ? 2 : 1;
  double invS2 = 1.0 / Math.Max(0.25, radius * radius * 0.62);
  for (int dy = -span; dy <= span; dy++) {
   int py = iy + dy;
   if (py < 0 || py >= h) continue;
   double ddy = py - y;
   for (int dx = -span; dx <= span; dx++) {
    int px = ix + dx;
    if (px < 0 || px >= w) continue;
    double ddx = px - x;
    double g = Math.Exp(-(ddx * ddx + ddy * ddy) * invS2);
    if (g > 0.05) BlendAddPixel(pInt, w, px, py, col, lum * g);
   }
  }
 }

 static unsafe void BlendAddPixel(int* pInt, int w, int x, int y, OrbColor col, double lum) {
  if (lum <= 0.005) return;
  int idx = y * w + x;
  int cur = pInt[idx];
  int ca = (cur >> 24) & 0xFF;
  int cr = (cur >> 16) & 0xFF;
  int cg = (cur >> 8) & 0xFF;
  int cb = cur & 0xFF;

  double add = lum * 255.0;
  int na = Math.Min(255, ca + (int)(add * 0.94));
  int nr = Math.Min(na, cr + (int)(col.R * add));
  int ng = Math.Min(na, cg + (int)(col.G * add));
  int nb = Math.Min(na, cb + (int)(col.B * add));
  pInt[idx] = (na << 24) | (nr << 16) | (ng << 8) | nb;
 }

 static byte ClampB(float v) {
  if (v <= 0f) return 0;
  if (v >= 255f) return 255;
  return (byte)v;
 }

 public static void ExtractAlbumPalette(BitmapSource bmp, out Color primary, out Color secondary) {
  primary = Color.FromRgb(0x00, 0xE5, 0xFF);
  secondary = Color.FromRgb(0x00, 0xF5, 0xD4);
  if (bmp == null) return;
  try {
   var fmt = new FormatConvertedBitmap(bmp, PixelFormats.Bgra32, null, 0);
   int pw = fmt.PixelWidth, ph = fmt.PixelHeight;
   if (pw <= 0 || ph <= 0) return;
   int stride = pw * 4;
   byte[] px = new byte[stride * ph];
   fmt.CopyPixels(px, stride, 0);
   long rSum = 0, gSum = 0, bSum = 0, count = 0;
   long rVivid = 0, gVivid = 0, bVivid = 0, vCount = 0;
   int stepY = Math.Max(1, ph / 24), stepX = Math.Max(1, pw / 24);
   for (int y = 0; y < ph; y += stepY) {
    for (int x = 0; x < pw; x += stepX) {
     int i = y * stride + x * 4;
     byte b = px[i], g = px[i + 1], r = px[i + 2];
     int max = Math.Max(r, Math.Max(g, b)), min = Math.Min(r, Math.Min(g, b));
     if (max < 25) continue;
     rSum += r; gSum += g; bSum += b; count++;
     if (max - min > 38 && max > 70) {
      rVivid += r; gVivid += g; bVivid += b; vCount++;
     }
    }
   }
   if (vCount > 0) {
    primary = Color.FromRgb((byte)Math.Min(255, rVivid / vCount + 25), (byte)Math.Min(255, gVivid / vCount + 30), (byte)Math.Min(255, bVivid / vCount + 35));
   } else if (count > 0) {
    primary = Color.FromRgb((byte)(rSum / count), (byte)(gSum / count), (byte)(bSum / count));
   }
   secondary = Color.FromRgb(
    (byte)((primary.R + 0x00) / 2),
    (byte)Math.Min(255, (primary.G + 0xE8) / 2),
    (byte)Math.Min(255, (primary.B + 0xFF) / 2)
   );
  } catch { }
 }
}

