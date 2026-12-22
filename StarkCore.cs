using System;
using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

class StarkVisualHost : FrameworkElement {
 public readonly DrawingVisual Visual = new DrawingVisual();
 public StarkVisualHost() { AddVisualChild(Visual); IsHitTestVisible = false; }
 protected override int VisualChildrenCount { get { return 1; } }
 protected override Visual GetVisualChild(int index) { return Visual; }
}

struct StarkParticle {
 public double Radius, Angle, Speed, Size, Phase, Ecc;
}

class StarkThemePalette {
 public Color Primary, Bright, Secondary, Warn, Error, Interrupt, BgInner;
 public SolidColorBrush PrimaryBrush, BrightBrush, DimBrush, WarnBrush, ErrorBrush, PanelBorder;
 public Pen RingPen, ThickPen, BarPen, BrightBarPen, WarnPen, ErrorPen, GridPen;
 public RadialGradientBrush SphereBrush, HaloBrush;

 public static StarkThemePalette Create(string themeName, double glowIntensity) {
  var p = new StarkThemePalette();
  string t = (themeName ?? "stark_cyan").ToLowerInvariant();
  if (t == "mark_gold") {
   p.Primary = Color.FromRgb(0xFF, 0xB8, 0x30);
   p.Bright = Color.FromRgb(0xFF, 0xEA, 0xA8);
   p.Secondary = Color.FromRgb(0xFF, 0x52, 0x32);
   p.BgInner = Color.FromRgb(0x28, 0x16, 0x06);
  } else if (t == "arctic_white") {
   p.Primary = Color.FromRgb(0xA8, 0xEC, 0xFF);
   p.Bright = Color.FromRgb(0xFF, 0xFF, 0xFF);
   p.Secondary = Color.FromRgb(0x4E, 0xA8, 0xFF);
   p.BgInner = Color.FromRgb(0x10, 0x24, 0x38);
  } else if (t == "stealth_cobalt") {
   p.Primary = Color.FromRgb(0x3C, 0x8E, 0xFF);
   p.Bright = Color.FromRgb(0x9A, 0xD8, 0xFF);
   p.Secondary = Color.FromRgb(0x00, 0xD4, 0xFF);
   p.BgInner = Color.FromRgb(0x08, 0x18, 0x38);
  } else {
   p.Primary = Color.FromRgb(0x00, 0xDC, 0xFF);
   p.Bright = Color.FromRgb(0xC8, 0xFC, 0xFF);
   p.Secondary = Color.FromRgb(0x18, 0x7A, 0xFF);
   p.BgInner = Color.FromRgb(0x08, 0x2A, 0x42);
  }
  p.Warn = Color.FromRgb(0xFF, 0xB4, 0x2E);
  p.Error = Color.FromRgb(0xFF, 0x52, 0x42);
  p.Interrupt = Color.FromRgb(0xFF, 0xEA, 0x9C);

  double g = Math.Max(0.2, Math.Min(1.4, glowIntensity));
  byte aDim = (byte)Math.Min(255, (int)(72 * g));
  byte aBar = (byte)Math.Min(255, (int)(195 * g));

  p.PrimaryBrush = FrozenBrush(p.Primary);
  p.BrightBrush = FrozenBrush(p.Bright);
  p.DimBrush = FrozenBrush(Color.FromArgb(aDim, p.Primary.R, p.Primary.G, p.Primary.B));
  p.WarnBrush = FrozenBrush(p.Warn);
  p.ErrorBrush = FrozenBrush(p.Error);
  p.PanelBorder = FrozenBrush(Color.FromArgb((byte)Math.Min(220, (int)(92 * g)), p.Primary.R, p.Primary.G, p.Primary.B));

  p.RingPen = FrozenPen(Color.FromArgb(145, p.Primary.R, p.Primary.G, p.Primary.B), 1.3);
  p.ThickPen = FrozenPen(Color.FromArgb(200, p.Bright.R, p.Bright.G, p.Bright.B), 2.4);
  p.BarPen = FrozenPen(Color.FromArgb(aBar, p.Primary.R, p.Primary.G, p.Primary.B), 2.2);
  p.BrightBarPen = FrozenPen(Color.FromArgb(230, p.Bright.R, p.Bright.G, p.Bright.B), 2.4);
  p.WarnPen = FrozenPen(Color.FromArgb(215, p.Warn.R, p.Warn.G, p.Warn.B), 2.2);
  p.ErrorPen = FrozenPen(Color.FromArgb(230, p.Error.R, p.Error.G, p.Error.B), 2.4);
  p.GridPen = FrozenPen(Color.FromArgb(46, p.Primary.R, p.Primary.G, p.Primary.B), 0.9);

  var sb = new RadialGradientBrush();
  sb.GradientStops.Add(new GradientStop(Color.FromArgb(255, p.Bright.R, p.Bright.G, p.Bright.B), 0.0));
  sb.GradientStops.Add(new GradientStop(Color.FromArgb((byte)Math.Min(255, (int)(220 * g)), p.Primary.R, p.Primary.G, p.Primary.B), 0.42));
  sb.GradientStops.Add(new GradientStop(Color.FromArgb((byte)Math.Min(255, (int)(110 * g)), p.Secondary.R, p.Secondary.G, p.Secondary.B), 0.78));
  sb.GradientStops.Add(new GradientStop(Color.FromArgb(0, p.Secondary.R, p.Secondary.G, p.Secondary.B), 1.0));
  sb.Freeze();
  p.SphereBrush = sb;

  var hb = new RadialGradientBrush();
  hb.GradientStops.Add(new GradientStop(Color.FromArgb((byte)Math.Min(255, (int)(92 * g)), p.Primary.R, p.Primary.G, p.Primary.B), 0.0));
  hb.GradientStops.Add(new GradientStop(Color.FromArgb(24, p.Secondary.R, p.Secondary.G, p.Secondary.B), 0.58));
  hb.GradientStops.Add(new GradientStop(Color.FromArgb(0, 0, 0, 0), 1.0));
  hb.Freeze();
  p.HaloBrush = hb;
  return p;
 }

 static SolidColorBrush FrozenBrush(Color c) { var b = new SolidColorBrush(c); b.Freeze(); return b; }
 static Pen FrozenPen(Color c, double w) {
  var pen = new Pen(FrozenBrush(c), w) { StartLineCap = PenLineCap.Round, EndLineCap = PenLineCap.Round };
  pen.Freeze();
  return pen;
 }
}

class StarkCoreEngine {
 const double Center = 310.0;
 readonly Grid host;
 readonly Canvas waveCanvas;
 readonly StarkVisualHost dynHost = new StarkVisualHost { Width = 620, Height = 620 };
 readonly StarkVisualHost waveHost = new StarkVisualHost();
 readonly Image[] ringImages = new Image[5];
 readonly RotateTransform[] ringRot = new RotateTransform[5];
 readonly ScaleTransform[] ringScale = new ScaleTransform[5];
 readonly System.Windows.Shapes.Ellipse haloEllipse, sphereEllipse, innerCoreEllipse;
 readonly ScaleTransform haloScale = new ScaleTransform(1, 1), sphereScale = new ScaleTransform(1, 1);
 readonly StarkParticle[] particles = new StarkParticle[28];
 readonly double[] waveHistory = new double[44];
 readonly Stopwatch clock = new Stopwatch();
 double lastTimeSec = 0, lastDrawSec = 0, lastVecSec = 0;
 string lastVecState = "";

 public StarkThemePalette Palette { get; private set; }
 double speedCur = 1.0, glowFactor = 1.0, animWeight = 1.0;
 double phaseTime = 0;
 double[] angles = new double[5];

 public bool PerfMode { get; set; }
 public bool ReduceMotion { get; set; }
 public string AnimIntensity { get; set; } // high, balanced, low
 public double ThemeGlow { get; set; }
 public string ThemeName { get; set; }

 public StarkCoreEngine(Grid coreHost, Canvas waveCanvasRef) {
  host = coreHost;
  waveCanvas = waveCanvasRef;
  ThemeName = "stark_cyan";
  ThemeGlow = 0.85;
  AnimIntensity = "high";
  Palette = StarkThemePalette.Create(ThemeName, ThemeGlow);

  haloEllipse = new System.Windows.Shapes.Ellipse {
   Width = 420, Height = 420, IsHitTestVisible = false, RenderTransformOrigin = new Point(0.5, 0.5),
   RenderTransform = haloScale, Fill = Palette.HaloBrush
  };
  sphereEllipse = new System.Windows.Shapes.Ellipse {
   Width = 152, Height = 152, IsHitTestVisible = false, RenderTransformOrigin = new Point(0.5, 0.5),
   RenderTransform = sphereScale, Fill = Palette.SphereBrush
  };
  innerCoreEllipse = new System.Windows.Shapes.Ellipse {
   Width = 54, Height = 54, IsHitTestVisible = false, RenderTransformOrigin = new Point(0.5, 0.5),
   RenderTransform = sphereScale, Fill = Palette.BrightBrush, Opacity = 0.88
  };

  host.Children.Add(haloEllipse);
  for (int i = 0; i < 5; i++) {
   ringRot[i] = new RotateTransform();
   ringScale[i] = new ScaleTransform(1, 1);
   var tg = new TransformGroup();
   tg.Children.Add(ringScale[i]);
   tg.Children.Add(ringRot[i]);
   ringImages[i] = new Image {
    Width = 620, Height = 620, IsHitTestVisible = false,
    RenderTransformOrigin = new Point(0.5, 0.5), RenderTransform = tg
   };
   RenderOptions.SetBitmapScalingMode(ringImages[i], BitmapScalingMode.LowQuality);
   host.Children.Add(ringImages[i]);
  }
  host.Children.Add(dynHost);
  host.Children.Add(sphereEllipse);
  host.Children.Add(innerCoreEllipse);

  waveCanvas.Children.Add(waveHost);

  var rnd = new Random(522);
  for (int i = 0; i < particles.Length; i++) {
   particles[i] = new StarkParticle {
    Radius = 112 + (i * 192.0 / particles.Length) + rnd.NextDouble() * 14,
    Angle = rnd.NextDouble() * Math.PI * 2,
    Speed = (i % 2 == 0 ? 1 : -1) * (0.28 + rnd.NextDouble() * 0.65),
    Size = 1.2 + (i % 4 == 0 ? 1.5 : 0.6),
    Phase = rnd.NextDouble() * Math.PI * 2,
    Ecc = 0.86 + rnd.NextDouble() * 0.24
   };
  }
  RebuildTheme(ThemeName, ThemeGlow);
  clock.Start();
 }

 public void RebuildTheme(string themeName, double glowIntensity) {
  ThemeName = themeName ?? "stark_cyan";
  ThemeGlow = Math.Max(0.25, Math.Min(1.3, glowIntensity));
  Palette = StarkThemePalette.Create(ThemeName, ThemeGlow);
  haloEllipse.Fill = Palette.HaloBrush;
  sphereEllipse.Fill = Palette.SphereBrush;
  innerCoreEllipse.Fill = Palette.BrightBrush;
  for (int i = 0; i < 5; i++) ringImages[i].Source = RenderRingLayer(i, Palette);
 }

 static Point Pol(double r, double rad) { return new Point(Center + r * Math.Cos(rad), Center + r * Math.Sin(rad)); }

 static void DrawArcSeg(DrawingContext d, Pen pen, double r, double startDeg, double sweepDeg) {
  double a0 = startDeg * Math.PI / 180.0;
  double a1 = (startDeg + sweepDeg) * Math.PI / 180.0;
  var sg = new StreamGeometry();
  using (var c = sg.Open()) {
   c.BeginFigure(Pol(r, a0), false, false);
   c.ArcTo(Pol(r, a1), new Size(r, r), 0, Math.Abs(sweepDeg) > 180, SweepDirection.Clockwise, true, false);
  }
  sg.Freeze();
  d.DrawGeometry(null, pen, sg);
 }

 static ImageSource RenderRingLayer(int idx, StarkThemePalette p) {
  var dv = new DrawingVisual();
  var faint = new Pen(new SolidColorBrush(Color.FromArgb(44, p.Primary.R, p.Primary.G, p.Primary.B)), 0.9); faint.Freeze();
  var mid = new Pen(new SolidColorBrush(Color.FromArgb(145, p.Primary.R, p.Primary.G, p.Primary.B)), 1.6); mid.Freeze();
  var crisp = new Pen(new SolidColorBrush(Color.FromArgb(220, p.Bright.R, p.Bright.G, p.Bright.B)), 2.2); crisp.Freeze();
  var plate = new Pen(new SolidColorBrush(Color.FromArgb(115, p.Primary.R, p.Primary.G, p.Primary.B)), 6.0); plate.Freeze();
  var amber = new Pen(new SolidColorBrush(Color.FromArgb(190, p.Warn.R, p.Warn.G, p.Warn.B)), 1.8); amber.Freeze();

  using (var d = dv.RenderOpen()) {
   if (idx == 0) {
    // Polar calibration grid & degree marks
    foreach (double r in new[] { 126, 178, 232, 286, 300 }) d.DrawEllipse(null, faint, new Point(Center, Center), r, r);
    for (int i = 0; i < 12; i++) {
     double rad = i * Math.PI / 6.0;
     d.DrawLine(faint, Pol(104, rad), Pol(300, rad));
    }
    for (int i = 0; i < 72; i++) {
     double rad = i * Math.PI / 36.0;
     bool maj = i % 6 == 0;
     d.DrawLine(maj ? mid : faint, Pol(maj ? 278 : 284, rad), Pol(292, rad));
     if (maj) d.DrawEllipse(p.BrightBrush, null, Pol(296, rad), 2.1, 2.1);
    }
   } else if (idx == 1) {
    // Rotating radar scan wedge
    var sg = new StreamGeometry();
    using (var c = sg.Open()) {
     c.BeginFigure(new Point(Center, Center), true, true);
     c.LineTo(Pol(280, -0.34), true, false);
     c.ArcTo(Pol(280, 0.34), new Size(280, 280), 0, false, SweepDirection.Clockwise, true, false);
    }
    sg.Freeze();
    var sweepBrush = new LinearGradientBrush(
     Color.FromArgb(56, p.Primary.R, p.Primary.G, p.Primary.B),
     Color.FromArgb(0, p.Secondary.R, p.Secondary.G, p.Secondary.B), 90);
    sweepBrush.Freeze();
    d.DrawGeometry(sweepBrush, null, sg);
    d.DrawLine(mid, new Point(Center, Center), Pol(282, 0.34));
   } else if (idx == 2) {
    // Outer mechanical broken arcs + notched brackets
    for (int k = 0; k < 4; k++) {
     double baseDeg = k * 90;
     DrawArcSeg(d, plate, 256, baseDeg + 8, 56);
     DrawArcSeg(d, crisp, 266, baseDeg + 14, 34);
     DrawArcSeg(d, mid, 244, baseDeg + 54, 24);
     double rTick = (baseDeg + 4) * Math.PI / 180.0;
     d.DrawEllipse(p.BrightBrush, null, Pol(256, rTick), 2.8, 2.8);
    }
   } else if (idx == 3) {
    // Segmented mid telemetry arcs
    for (int k = 0; k < 8; k++) {
     double baseDeg = k * 45;
     DrawArcSeg(d, k % 2 == 0 ? crisp : mid, 206, baseDeg + 5, 28);
     DrawArcSeg(d, k == 1 || k == 5 ? amber : plate, 194, baseDeg + 12, 18);
    }
    DrawArcSeg(d, mid, 168, 0, 150);
    DrawArcSeg(d, mid, 168, 180, 150);
   } else if (idx == 4) {
    // Inner geared reactor collar + triangular energy reticle
    for (int i = 0; i < 36; i++) {
     double rad = i * Math.PI / 18.0;
     d.DrawLine(i % 3 == 0 ? crisp : mid, Pol(104, rad), Pol(i % 3 == 0 ? 132 : 122, rad));
    }
    for (int k = 0; k < 3; k++) {
     double b = k * 120;
     DrawArcSeg(d, crisp, 140, b + 14, 78);
     double r0 = (b - 90) * Math.PI / 180.0;
     double r1 = (b + 30) * Math.PI / 180.0;
     d.DrawLine(faint, Pol(88, r0), Pol(88, r1));
    }
   }
  }
  var bmp = new RenderTargetBitmap(620, 620, 96, 96, PixelFormats.Pbgra32);
  bmp.Render(dv);
  bmp.Freeze();
  return bmp;
 }

 public bool Step(string state, double pulse, bool hasError) {
  double now = clock.Elapsed.TotalSeconds;
  bool activeAudio = (state == "listening" || state == "speaking" || state == "interrupted");
  bool activeBusy = (state == "thinking" || state == "executing" || hasError || pulse > 0.02);
  // Adaptive frame pacing: Idle 15 FPS (66ms), Thinking/Executing ~33 FPS, Listening/Speaking up to 60 FPS
  double minFrame = PerfMode ? (activeAudio ? 0.032 : 0.080) : (activeAudio ? 0.0155 : activeBusy ? 0.030 : 0.065);
  if ((now - lastDrawSec) < minFrame) return false;
  lastDrawSec = now;
  double dt = Math.Min(0.10, Math.Max(0.001, now - lastTimeSec));
  lastTimeSec = now;

  animWeight = ReduceMotion ? 0.0 : AnimIntensity == "low" ? 0.45 : AnimIntensity == "balanced" ? 0.78 : 1.0;

  double targetSpeed = 1.0;
  double targetGlow = 0.85;
  double expand = 1.0;
  if (state == "listening") { targetSpeed = 1.75; targetGlow = 1.1; expand = 1.045; }
  else if (state == "thinking") { targetSpeed = 3.6; targetGlow = 1.05; expand = 1.02; }
  else if (state == "speaking") { targetSpeed = 2.35; targetGlow = 1.05 + pulse * 0.35; expand = 1.01 + pulse * 0.04; }
  else if (state == "executing") { targetSpeed = 3.0; targetGlow = 1.15; expand = 1.03; }
  else if (state == "interrupted") { targetSpeed = 4.6; targetGlow = 1.3; expand = 1.07; }
  else if (hasError || state == "error") { targetSpeed = 0.8; targetGlow = 1.0; }

  speedCur += (targetSpeed - speedCur) * Math.Min(1.0, dt * 6.5);
  glowFactor += (targetGlow - glowFactor) * Math.Min(1.0, dt * 8.0);
  phaseTime += dt;

  double mult = animWeight * speedCur;
  if (state != "idle") angles[0] = (angles[0] + dt * 3.5 * mult) % 360.0;
  if (activeAudio || activeBusy) angles[1] = (angles[1] + dt * (state == "executing" || state == "listening" ? 58.0 : 22.0) * Math.Max(0.15, animWeight)) % 360.0;
  angles[2] = (angles[2] - dt * 16.0 * mult) % 360.0;
  angles[3] = (angles[3] + dt * (state == "thinking" ? 46.0 : 24.0) * mult) % 360.0;
  angles[4] = (angles[4] - dt * 32.0 * mult) % 360.0;

  for (int i = 0; i < 5; i++) {
   if (Math.Abs(ringRot[i].Angle - angles[i]) > 0.05) ringRot[i].Angle = angles[i];
   double sc = i == 0 ? 1.0 : (1.0 + (expand - 1.0) * (1.0 + (i * 0.12)) + pulse * (i == 4 ? 0.06 : 0.025));
   if (Math.Abs(ringScale[i].ScaleX - sc) > 0.002) { ringScale[i].ScaleX = sc; ringScale[i].ScaleY = sc; }
  }
  double targetSweepOp = ReduceMotion ? 0.0 : (state == "executing" || state == "listening" ? 0.78 : state == "thinking" ? 0.45 : 0.0);
  if (Math.Abs(ringImages[1].Opacity - targetSweepOp) > 0.01) ringImages[1].Opacity = targetSweepOp;

  double breath = (ReduceMotion || !activeAudio && !activeBusy) ? 0.0 : Math.Sin(phaseTime * 2.2) * 0.025;
  double coreSc = 1.0 + breath + pulse * 0.28 + (state == "listening" ? 0.06 : 0.0);
  if (Math.Abs(sphereScale.ScaleX - coreSc) > 0.002) { sphereScale.ScaleX = coreSc; sphereScale.ScaleY = coreSc; }
  double hSc = 1.0 + breath * 1.4 + pulse * 0.34;
  if (Math.Abs(haloScale.ScaleX - hSc) > 0.002) { haloScale.ScaleX = hSc; haloScale.ScaleY = hSc; }
  double hOp = Math.Min(1.0, (0.58 + pulse * 0.4) * glowFactor);
  if (Math.Abs(haloEllipse.Opacity - hOp) > 0.01) haloEllipse.Opacity = hOp;

  bool drawVec = activeAudio || activeBusy || lastVecState != state || (now - lastVecSec) >= 1.0;
  if (drawVec) {
   lastVecState = state;
   lastVecSec = now;
   // Dynamic single-pass visual host (radial audio spectrum + orbital particles + executing reticle)
   using (var d = dynHost.Visual.RenderOpen()) {
   const int bars = 64;
   double audioAmp = (state == "speaking" || state == "listening") ? (0.14 + pulse * 0.92) : (state == "thinking" || state == "executing" ? 0.22 : 0.06);
   for (int i = 0; i < bars; i++) {
    double rad = (i * 2.0 * Math.PI / bars) + (phaseTime * 0.35 * (ReduceMotion ? 0 : 1));
    double harmonic = 0.5 + 0.5 * Math.Sin(i * 0.45 + phaseTime * 7.2) * Math.Cos(i * 0.2 - phaseTime * 3.8);
    double len = 4.0 + audioAmp * (12.0 + 36.0 * harmonic);
    var pen = (i % 8 == 0 || len > 32) ? Palette.BrightBarPen : Palette.BarPen;
    d.DrawLine(pen, Pol(150.0, rad), Pol(150.0 + len, rad));
   }

   if (!PerfMode && !ReduceMotion) {
    double pSpeedMult = (state == "thinking" || state == "executing" || state == "speaking") ? 2.1 : state == "listening" ? 1.55 : 0.65;
    int count = AnimIntensity == "low" ? 12 : AnimIntensity == "balanced" ? 20 : particles.Length;
    for (int i = 0; i < count; i++) {
     particles[i].Angle += dt * particles[i].Speed * pSpeedMult;
     double rOsc = particles[i].Radius + Math.Sin(phaseTime * 2.1 + particles[i].Phase) * (6.0 + pulse * 14.0);
     double x = Center + rOsc * Math.Cos(particles[i].Angle);
     double y = Center + rOsc * particles[i].Ecc * Math.Sin(particles[i].Angle);
     var br = (i % 5 == 0) ? Palette.BrightBrush : Palette.PrimaryBrush;
     d.DrawEllipse(br, null, new Point(x, y), particles[i].Size, particles[i].Size);
    }
   }

   if (state == "executing") {
    double r = 104 + 6 * Math.Sin(phaseTime * 6.0);
    for (int q = 0; q < 4; q++) {
     double a = q * Math.PI / 2.0 + phaseTime * 1.4;
     d.DrawLine(Palette.BrightBarPen, Pol(r, a), Pol(r + 22, a));
     d.DrawEllipse(Palette.BrightBrush, null, Pol(r + 26, a), 3.0, 3.0);
    }
   } else if (hasError || state == "error") {
    DrawArcSeg(d, Palette.ErrorPen, 162, (phaseTime * 40) % 360, 110);
    DrawArcSeg(d, Palette.WarnPen, 162, (phaseTime * 40 + 180) % 360, 110);
   } else if (state == "interrupted") {
    DrawArcSeg(d, Palette.WarnPen, 174, 0, 359);
   }
  }
  }

  // Shift waveform bar buffer & render bottom audio spectrum cleanly
  if (drawVec) {
   for (int i = 0; i < waveHistory.Length - 1; i++) waveHistory[i] = waveHistory[i + 1];
   double carrier = ReduceMotion ? 0.08 : (0.12 + 0.07 * Math.Sin(phaseTime * 5.2));
   double rawWave = Math.Max(carrier, Math.Min(1.0, pulse * 1.15 + (state == "thinking" || state == "executing" ? 0.22 + 0.14 * Math.Sin(phaseTime * 9.0) : 0.0)));
   waveHistory[waveHistory.Length - 1] = rawWave;

   double w = waveCanvas.ActualWidth > 20 ? waveCanvas.ActualWidth : 640;
   double h = waveCanvas.ActualHeight > 8 ? waveCanvas.ActualHeight : 24;
   using (var dw = waveHost.Visual.RenderOpen()) {
    dw.DrawLine(Palette.GridPen, new Point(0, h * 0.5), new Point(w, h * 0.5));
    int n = waveHistory.Length;
    double dx = w / n;
    for (int i = 0; i < n; i++) {
     double mag = waveHistory[i] * (0.65 + 0.35 * Math.Sin(i * 0.55 + phaseTime * 8.0));
     double bh = Math.Max(2.0, mag * (h - 4));
     double x = i * dx + dx * 0.5;
     double y0 = (h - bh) * 0.5;
     dw.DrawLine(mag > 0.45 ? Palette.BrightBarPen : Palette.BarPen, new Point(x, y0), new Point(x, y0 + bh));
    }
   }
  }
  return true;
 }
}

