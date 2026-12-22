using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using System.Windows.Threading;
using Forms = System.Windows.Forms;
using Dict = System.Collections.Generic.Dictionary<string, object>;

class AuroraNotifItem {
 public string Kind;     // "music" | "task" | "success" | "info" | "warn"
 public string Title;
 public string Subtitle;
 public double Progress; // < 0 means no bar, 0..1 shows amber progress bar
 public BitmapSource Art;
 public bool HasPause;
 public bool HasStop;
 public DateTime QueuedAt;
}

partial class JarvisOrb {
 static string auroraPrefPath = System.IO.Path.Combine(dir, "aurora_prefs.json");

 // Aurora visual & UX preferences
 bool auroraEnabled = true;
 string auroraMode = "compact";       // "compact" | "expanded" | "pinned"
 double auroraOrbScale = 1.0;
 int auroraCompactDia = 92;
 string auroraParticleTier = "high";  // "high" | "balanced" | "low"
 double auroraGlow = 0.95;
 double auroraAnim = 1.0;
 string auroraAccentHex = "#00E5FF";
 double auroraPanelAlpha = 0.84;
 double auroraFontScale = 1.0;
 bool auroraAdaptiveColors = true;

 bool auroraTopmost = true;
 bool auroraAutoCollapse = true;
 int auroraCollapseSec = 8;
 bool auroraEdgeDock = true;
 bool auroraEdgeHide = false;
 bool auroraRememberPos = true;
 bool auroraStartupAnim = true;
 double auroraAnchorX = -1, auroraAnchorY = -1;

 string auroraSingleClick = "talk";   // "talk" | "expand" | "none"
 string auroraDoubleClick = "expand"; // "expand" | "talk" | "none"
 string auroraLongPress = "mute";     // "mute" | "silence" | "none"
 bool auroraScrollVol = true;
 bool auroraNotifications = true;
 int auroraNotifSec = 4;

 bool auroraMusicVisible = true;
 bool auroraAlbumArt = true;
 bool auroraMusicPalette = true;
 bool auroraMusicViz = true;

 string auroraPerfMode = "auto";      // "auto" | "high" | "balanced" | "battery"
 int auroraMaxFps = 60;
 string auroraSettingsTab = "Appearance";

 // Aurora Windows & Controls
 Window auroraPanelWin, auroraCompactWin, auroraIslandWin;
 Grid auroraRoot;
 Border auroraOuterBorder, auroraSettingsShade, auroraStatusCard, auroraTaskCard, auroraMusicCard, auroraTelemCard, auroraComposerBar, auroraStateBadge;
 Border auroraAlbumImgFill, auroraSeekTrack, auroraSeekFill;
 StackPanel auroraChatList, auroraTaskSteps, auroraSettingsTabs, auroraSettingsBody;
 ScrollViewer auroraChatScroll;
 TextBox auroraInputBox;
 TextBlock auroraBootText, auroraStateText, auroraConnText, auroraTaskTitle, auroraMusicTitle, auroraMusicArtist, auroraPosText, auroraDurText;
 TextBlock auroraCpuText, auroraGpuText, auroraRamText, auroraBatText, auroraInputPlaceholder;
 Ellipse auroraStateDot;
 Viewbox auroraAlbumPlaceholder;
 System.Windows.Shapes.Path auroraPlayGlyph, auroraPinGlyph, auroraMicGlyph;
 Image auroraHeroRibbonImg, auroraHeroOrbImg, auroraWaveImg, auroraCompactOrbImg, auroraIslandOrbImg;
 Button auroraStopSpeechBtn, auroraReconnectBtn, auroraPlayPauseBtn;

 // Compact & Island controls
 Border auroraIslandCard, auroraIslandProgBg, auroraIslandProgFill, auroraIslandArtBox, auroraIslandActionBtn;
 TextBlock auroraIslandTitle, auroraIslandSub;
 System.Windows.Shapes.Path auroraIslandBadgeGlyph, auroraIslandActionGlyph;
 Viewbox auroraIslandBadgeBox;

 // Audio & Rendering Engine
 readonly AuroraOrbEngine auroraEngine = new AuroraOrbEngine();
 DispatcherTimer auroraRenderTimer, auroraCollapseTimer, auroraLongPressTimer, auroraClickTimer, auroraIslandTimer;
 readonly Stopwatch auroraPerfWatch = Stopwatch.StartNew();
 readonly float[] latestAudioBands = new float[32];
 bool hasLatestBands = false;
 DateTime latestBandsAt = DateTime.MinValue;
 DateTime wakePulseUntil = DateTime.MinValue;
 string auroraSettingsOpenPane = "";
 bool auroraPanelShown = false, auroraCompactShown = false, auroraIslandShown = false;
 bool auroraMouseOverPanel = false, auroraMouseOverCompact = false;
 bool auroraHiddenByEdge = false;
 bool auroraStartupRunning = false;
 double auroraBootPhase = 0.0;
 double avgFrameRenderMs = 8.0;
 string lastNavAuroraSurface = "";
 double auroraTelGpuIgpu = -1, auroraTelGpuDgpu = -1;
 string auroraTelGpuLabel = "GPU";
 BitmapSource currentAlbumBitmap = null;
 string lastIslandSig = "";
 DateTime lastIslandSigAt = DateTime.MinValue;
 readonly Queue<AuroraNotifItem> auroraIslandQueue = new Queue<AuroraNotifItem>();
 AuroraNotifItem activeIsland = null;
 readonly List<string[]> auroraTaskItems = new List<string[]>(); // [status: done|active|pending, label]
 string auroraCurrentTaskTitle = "";

 // Gesture state
 Point dragStartScreen;
 bool isDraggingCompact = false, dragMoved = false, longPressDone = false;
 Window dragTargetWin = null;
 double dragWinStartX, dragWinStartY;
 string clickOrigin = "";

 void ReadAuroraPrefs() {
  if (checking) return;
  try {
   if (!File.Exists(auroraPrefPath)) return;
   var d = js.Deserialize<Dict>(File.ReadAllText(auroraPrefPath));
   if (d == null) return;
   if (d.ContainsKey("auroraEnabled")) auroraEnabled = True(d, "auroraEnabled");
   string am = Val(d, "auroraMode"); if (am == "compact" || am == "expanded" || am == "pinned") auroraMode = am;
   string pt = Val(d, "auroraParticleTier"); if (pt == "high" || pt == "balanced" || pt == "low") auroraParticleTier = pt;
   string pm = Val(d, "auroraPerfMode"); if (pm == "auto" || pm == "high" || pm == "balanced" || pm == "battery") auroraPerfMode = pm;
   string ac = Val(d, "auroraAccentHex"); if (ac.StartsWith("#") && ac.Length == 7) auroraAccentHex = ac;
   string sc = Val(d, "auroraSingleClick"); if (sc == "talk" || sc == "expand" || sc == "none") auroraSingleClick = sc;
   string dc = Val(d, "auroraDoubleClick"); if (dc == "expand" || dc == "talk" || dc == "none") auroraDoubleClick = dc;
   string lp = Val(d, "auroraLongPress"); if (lp == "mute" || lp == "silence" || lp == "none") auroraLongPress = lp;

   if (d.ContainsKey("auroraAdaptiveColors")) auroraAdaptiveColors = True(d, "auroraAdaptiveColors");
   if (d.ContainsKey("auroraTopmost")) auroraTopmost = True(d, "auroraTopmost");
   if (d.ContainsKey("auroraAutoCollapse")) auroraAutoCollapse = True(d, "auroraAutoCollapse");
   if (d.ContainsKey("auroraEdgeDock")) auroraEdgeDock = True(d, "auroraEdgeDock");
   if (d.ContainsKey("auroraEdgeHide")) auroraEdgeHide = True(d, "auroraEdgeHide");
   if (d.ContainsKey("auroraRememberPos")) auroraRememberPos = True(d, "auroraRememberPos");
   if (d.ContainsKey("auroraStartupAnim")) auroraStartupAnim = True(d, "auroraStartupAnim");
   if (d.ContainsKey("auroraScrollVol")) auroraScrollVol = True(d, "auroraScrollVol");
   if (d.ContainsKey("auroraNotifications")) auroraNotifications = True(d, "auroraNotifications");
   if (d.ContainsKey("auroraMusicVisible")) auroraMusicVisible = True(d, "auroraMusicVisible");
   if (d.ContainsKey("auroraAlbumArt")) auroraAlbumArt = True(d, "auroraAlbumArt");
   if (d.ContainsKey("auroraMusicPalette")) auroraMusicPalette = True(d, "auroraMusicPalette");
   if (d.ContainsKey("auroraMusicViz")) auroraMusicViz = True(d, "auroraMusicViz");

   int iv; double dv;
   if (int.TryParse(Val(d, "auroraCompactDia"), out iv) && iv >= 70 && iv <= 120) auroraCompactDia = iv;
   if (int.TryParse(Val(d, "auroraCollapseSec"), out iv) && iv >= 4 && iv <= 30) auroraCollapseSec = iv;
   if (int.TryParse(Val(d, "auroraNotifSec"), out iv) && iv >= 2 && iv <= 10) auroraNotifSec = iv;
   if (int.TryParse(Val(d, "auroraMaxFps"), out iv) && (iv == 30 || iv == 60)) auroraMaxFps = iv;
   if (double.TryParse(Val(d, "auroraOrbScale"), NumberStyles.Float, CultureInfo.InvariantCulture, out dv) && dv >= 0.8 && dv <= 1.25) auroraOrbScale = dv;
   if (double.TryParse(Val(d, "auroraGlow"), NumberStyles.Float, CultureInfo.InvariantCulture, out dv) && dv >= 0.3 && dv <= 1.35) auroraGlow = dv;
   if (double.TryParse(Val(d, "auroraAnim"), NumberStyles.Float, CultureInfo.InvariantCulture, out dv) && dv >= 0.3 && dv <= 1.35) auroraAnim = dv;
   if (double.TryParse(Val(d, "auroraPanelAlpha"), NumberStyles.Float, CultureInfo.InvariantCulture, out dv) && dv >= 0.5 && dv <= 0.98) auroraPanelAlpha = dv;
   if (double.TryParse(Val(d, "auroraFontScale"), NumberStyles.Float, CultureInfo.InvariantCulture, out dv) && dv >= 0.85 && dv <= 1.2) auroraFontScale = dv;
   if (auroraRememberPos &&
       double.TryParse(Val(d, "auroraAnchorX"), NumberStyles.Float, CultureInfo.InvariantCulture, out dv) && dv >= -4000 && dv < 20000) auroraAnchorX = dv;
   if (auroraRememberPos &&
       double.TryParse(Val(d, "auroraAnchorY"), NumberStyles.Float, CultureInfo.InvariantCulture, out dv) && dv >= -4000 && dv < 20000) auroraAnchorY = dv;
  } catch { }
 }

 void SaveAuroraPrefs() {
  if (checking) return;
  try {
   Directory.CreateDirectory(dir);
   File.WriteAllText(auroraPrefPath, js.Serialize(new {
    auroraEnabled, auroraMode, auroraOrbScale, auroraCompactDia, auroraParticleTier, auroraGlow, auroraAnim,
    auroraAccentHex, auroraPanelAlpha, auroraFontScale, auroraAdaptiveColors, auroraTopmost, auroraAutoCollapse,
    auroraCollapseSec, auroraEdgeDock, auroraEdgeHide, auroraRememberPos, auroraStartupAnim, auroraAnchorX, auroraAnchorY,
    auroraSingleClick, auroraDoubleClick, auroraLongPress, auroraScrollVol, auroraNotifications, auroraNotifSec,
    auroraMusicVisible, auroraAlbumArt, auroraMusicPalette, auroraMusicViz, auroraPerfMode, auroraMaxFps
   }));
  } catch { }
 }

 void InitAuroraWindows() {
  if(!checking){return;}
  if (auroraPanelWin != null) return;
  ReadAuroraPrefs();
  if(!checking)auroraEnabled=true;

  // 1. Expanded Frosted Glass Interaction Window
  auroraRoot = (Grid)System.Windows.Markup.XamlReader.Parse(Read("auroraview"));
  auroraPanelWin = new Window {
   Title = "JARVIS 6.2 — Aurora",
   WindowStyle = WindowStyle.None,
   ResizeMode = ResizeMode.NoResize,
   AllowsTransparency = true,
   Background = Brushes.Transparent,
   SizeToContent = SizeToContent.Height,
   Width = 404,
   ShowInTaskbar = !checking,
   ShowActivated = false,
   Topmost = auroraTopmost,
   WindowStartupLocation = WindowStartupLocation.Manual,
   Content = auroraRoot
  };

  auroraOuterBorder = AGet<Border>("AuroraOuterBorder");
  auroraSettingsShade = AGet<Border>("AuroraSettingsShade");
  auroraStatusCard = AGet<Border>("AuroraStatusCard");
  auroraTaskCard = AGet<Border>("AuroraTaskCard");
  auroraMusicCard = AGet<Border>("AuroraMusicCard");
  auroraTelemCard = AGet<Border>("AuroraTelemCard");
  auroraComposerBar = AGet<Border>("AuroraComposerBar");
  auroraStateBadge = AGet<Border>("AuroraStateBadge");
  auroraAlbumImgFill = AGet<Border>("AuroraAlbumImgFill");
  auroraSeekTrack = AGet<Border>("AuroraSeekTrack");
  auroraSeekFill = AGet<Border>("AuroraSeekFill");

  auroraChatList = AGet<StackPanel>("AuroraChatList");
  auroraTaskSteps = AGet<StackPanel>("AuroraTaskSteps");
  auroraSettingsTabs = AGet<StackPanel>("AuroraSettingsTabs") ?? new StackPanel();
  var tabsWrap = auroraRoot.FindName("AuroraSettingsTabs") as WrapPanel;
  auroraChatScroll = AGet<ScrollViewer>("AuroraChatScroll");
  auroraSettingsBody = AGet<StackPanel>("AuroraSettingsBody");
  auroraInputBox = AGet<TextBox>("AuroraInputBox");
  auroraInputPlaceholder = AGet<TextBlock>("AuroraInputPlaceholder");

  auroraBootText = AGet<TextBlock>("AuroraBootText");
  auroraStateText = AGet<TextBlock>("AuroraStateText");
  auroraConnText = AGet<TextBlock>("AuroraConnText");
  auroraTaskTitle = AGet<TextBlock>("AuroraTaskTitle");
  auroraMusicTitle = AGet<TextBlock>("AuroraMusicTitle");
  auroraMusicArtist = AGet<TextBlock>("AuroraMusicArtist");
  auroraPosText = AGet<TextBlock>("AuroraPosText");
  auroraDurText = AGet<TextBlock>("AuroraDurText");
  auroraCpuText = AGet<TextBlock>("AuroraCpuText");
  auroraGpuText = AGet<TextBlock>("AuroraGpuText");
  auroraRamText = AGet<TextBlock>("AuroraRamText");
  auroraBatText = AGet<TextBlock>("AuroraBatText");

  auroraStateDot = AGet<Ellipse>("AuroraStateDot");
  auroraAlbumPlaceholder = AGet<Viewbox>("AuroraAlbumPlaceholder");
  auroraPlayGlyph = AGet<System.Windows.Shapes.Path>("AuroraPlayGlyph");
  auroraPinGlyph = AGet<System.Windows.Shapes.Path>("AuroraPinGlyph");
  auroraMicGlyph = AGet<System.Windows.Shapes.Path>("AuroraMicGlyph");

  auroraHeroRibbonImg = AGet<Image>("AuroraHeroRibbonImg");
  auroraHeroOrbImg = AGet<Image>("AuroraHeroOrbImg");
  auroraWaveImg = AGet<Image>("AuroraWaveImg");
  auroraStopSpeechBtn = AGet<Button>("AuroraStopSpeechBtn");
  auroraReconnectBtn = AGet<Button>("AuroraReconnectBtn");
  auroraPlayPauseBtn = AGet<Button>("AuroraPlayPauseBtn");

  auroraHeroRibbonImg.Source = auroraEngine.HeroRibbonBitmap;
  auroraHeroOrbImg.Source = auroraEngine.OrbBitmap;
  auroraWaveImg.Source = auroraEngine.WaveBitmap;

  // Wire Expanded Panel controls
  AGet<Button>("AuroraPinBtn").Click += (s, e) => {
   SetAuroraMode(auroraMode == "pinned" ? "expanded" : "pinned", false);
  };
  AGet<Button>("AuroraCollapseBtn").Click += (s, e) => SetAuroraMode("compact", false);
  AGet<Button>("AuroraSettingsBtn").Click += (s, e) => {
   if (auroraSettingsShade.Visibility == Visibility.Visible) CloseAuroraSettings();
   else OpenAuroraSettings();
  };
  AGet<Button>("AuroraSettingsCloseBtn").Click += (s, e) => CloseAuroraSettings();
  auroraStopSpeechBtn.Click += (s, e) => { Post("silence"); TriggerInterruptedVisual(); };
  auroraReconnectBtn.Click += (s, e) => { Start(); };
  AGet<Button>("AuroraTaskStopBtn").Click += (s, e) => { Post("silence"); MarkAuroraTaskStopped(); };

  AGet<Button>("AuroraPrevBtn").Click += (s, e) => Post("music", "", "previous");
  auroraPlayPauseBtn.Click += (s, e) => Post("music", "", "toggle");
  AGet<Button>("AuroraNextBtn").Click += (s, e) => Post("music", "", "next");
  auroraSeekTrack.MouseLeftButtonUp += (s, e) => {
   if (!ready || mediaDurS <= 0) return;
   double frac = Math.Max(0.0, Math.Min(1.0, e.GetPosition(auroraSeekTrack).X / Math.Max(1.0, auroraSeekTrack.ActualWidth)));
   int pos = (int)Math.Round(frac * mediaDurS);
   try { Write(js.Serialize(new { kind = "music", action = "seek", pos_s = pos })); } catch { }
  };

  AGet<Button>("AuroraMicCircleBtn").Click += (s, e) => { Talk(); MarkAuroraActivity(); };
  auroraInputBox.TextChanged += (s, e) => {
   auroraInputPlaceholder.Visibility = auroraInputBox.Text.Length == 0 ? Visibility.Visible : Visibility.Hidden;
   MarkAuroraActivity();
  };
  auroraInputBox.KeyDown += (s, e) => {
   if (e.Key == Key.Enter) { SendFromAurora(); e.Handled = true; }
  };
  auroraPanelWin.PreviewKeyDown += (s, e) => {
   if (e.Key == Key.Escape) {
    if (auroraSettingsOpenPane != "") CloseAuroraSettings();
    else if (state == "speaking" || state == "listening" || state == "executing") Post("silence");
    else if (auroraMode != "pinned") SetAuroraMode("compact", false);
    e.Handled = true;
   }
  };
  auroraPanelWin.MouseEnter += (s, e) => { auroraMouseOverPanel = true; };
  auroraPanelWin.MouseLeave += (s, e) => { auroraMouseOverPanel = false; ScheduleAutoCollapse(); };
  auroraPanelWin.Closing += (s, e) => {
   if (!exiting && !closing) {
    e.Cancel = true;
    ParkAuroraToTray();
   }
  };

  BindDragAndGestures(AGet<FrameworkElement>("AuroraDragHeader"), auroraPanelWin, "header");
  BindDragAndGestures(AGet<FrameworkElement>("AuroraHeroOrbBox"), auroraPanelWin, "hero_orb");

  // 2. Compact Floating Orb Window (Reference Image 2)
  auroraCompactOrbImg = new Image { Source = auroraEngine.OrbBitmap, Stretch = Stretch.Uniform };
  var compactGrid = new Grid { Background = Brushes.Transparent, Cursor = Cursors.Hand };
  compactGrid.Children.Add(auroraCompactOrbImg);
  auroraCompactWin = new Window {
   Title = "JARVIS 6.2 — Compact Orb",
   WindowStyle = WindowStyle.None,
   ResizeMode = ResizeMode.NoResize,
   AllowsTransparency = true,
   Background = Brushes.Transparent,
   ShowInTaskbar = false,
   ShowActivated = false,
   Topmost = auroraTopmost,
   WindowStartupLocation = WindowStartupLocation.Manual,
   Width = auroraCompactDia + 22,
   Height = auroraCompactDia + 22,
   Content = compactGrid
  };
  auroraCompactWin.MouseEnter += (s, e) => {
   auroraMouseOverCompact = true;
   if (auroraHiddenByEdge) RevealFromEdge();
  };
  auroraCompactWin.MouseLeave += (s, e) => { auroraMouseOverCompact = false; };
  BindDragAndGestures(compactGrid, auroraCompactWin, "compact_orb");
  BindAuroraContextMenu(compactGrid);
  BindAuroraContextMenu(AGet<FrameworkElement>("AuroraHeroOrbBox"));
  auroraCompactWin.Closing += (s, e) => { if (!exiting && !closing) e.Cancel = true; };

  // 3. Dynamic Notification Island Window (Reference Image 1)
  BuildAuroraIslandWindow();

  // Timers
  auroraRenderTimer = new DispatcherTimer(DispatcherPriority.Render) { Interval = TimeSpan.FromMilliseconds(50) };
  auroraRenderTimer.Tick += OnAuroraRenderTick;
  auroraCollapseTimer = new DispatcherTimer();
  auroraCollapseTimer.Tick += (s, e) => {
   auroraCollapseTimer.Stop();
   if (ShouldCollapseNow()) SetAuroraMode("compact", false);
   else ScheduleAutoCollapse();
  };
  auroraLongPressTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(480) };
  auroraLongPressTimer.Tick += (s, e) => {
   auroraLongPressTimer.Stop();
   if (!isDraggingCompact && !dragMoved) {
    longPressDone = true;
    HandleOrbLongPress();
   }
  };
  auroraClickTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(210) };
  auroraClickTimer.Tick += (s, e) => {
   auroraClickTimer.Stop();
   HandleOrbSingleClick(clickOrigin);
  };
  auroraIslandTimer = new DispatcherTimer();
  auroraIslandTimer.Tick += (s, e) => {
   auroraIslandTimer.Stop();
   DismissAuroraIsland();
  };

  if (checking) {
   auroraPanelWin.Opacity = 0; auroraPanelWin.Left = -20000; auroraPanelWin.Top = 0;
   auroraCompactWin.Opacity = 0; auroraCompactWin.Left = -20000; auroraCompactWin.Top = 0;
   auroraIslandWin.Opacity = 0; auroraIslandWin.Left = -20000; auroraIslandWin.Top = 0;
  }

  ApplyAuroraVisualPrefs();
  SyncAuroraUi();
 }

 void BuildAuroraIslandWindow() {
  auroraIslandOrbImg = new Image { Source = auroraEngine.OrbBitmap, Width = 42, Height = 42, Stretch = Stretch.Uniform };
  auroraIslandTitle = new TextBlock { Text = "", FontSize = 13.5, FontWeight = FontWeights.SemiBold, Foreground = ColorOf("#F5FAFF"), TextTrimming = TextTrimming.CharacterEllipsis };
  auroraIslandSub = new TextBlock { Text = "", FontSize = 11.5, Foreground = ColorOf("#B5CADB"), Margin = new Thickness(0, 1, 0, 0), TextTrimming = TextTrimming.CharacterEllipsis };
  auroraIslandProgFill = new Border { Height = 3, CornerRadius = new CornerRadius(1.5), Background = ColorOf("#FFB347"), HorizontalAlignment = HorizontalAlignment.Left, Width = 0 };
  auroraIslandProgBg = new Border { Height = 3, CornerRadius = new CornerRadius(1.5), Background = ColorOf("#28FFFFFF"), Margin = new Thickness(0, 5, 0, 0), Visibility = Visibility.Collapsed, Child = auroraIslandProgFill };

  auroraIslandBadgeGlyph = new System.Windows.Shapes.Path { Data = Geometry.Parse("M5,12 L10,17 L19,7"), Stroke = ColorOf("#00F5D4"), StrokeThickness = 2.2, StrokeStartLineCap = PenLineCap.Round, StrokeEndLineCap = PenLineCap.Round, StrokeLineJoin = PenLineJoin.Round };
  var canvas = new Canvas { Width = 24, Height = 24 };
  canvas.Children.Add(auroraIslandBadgeGlyph);
  auroraIslandBadgeBox = new Viewbox { Width = 17, Height = 17, Child = canvas };
  auroraIslandArtBox = new Border {
   Width = 38, Height = 38, CornerRadius = new CornerRadius(10), Background = ColorOf("#14283F"),
   BorderBrush = ColorOf("#3A8BE9FF"), BorderThickness = new Thickness(0.9),
   Margin = new Thickness(10, 0, 11, 0), Child = auroraIslandBadgeBox
  };

  auroraIslandActionGlyph = new System.Windows.Shapes.Path { Data = Geometry.Parse("M7,7 L17,17 M17,7 L7,17"), Stroke = ColorOf("#D2E6F7"), StrokeThickness = 1.8, StrokeStartLineCap = PenLineCap.Round };
  var actCanvas = new Canvas { Width = 24, Height = 24 };
  actCanvas.Children.Add(auroraIslandActionGlyph);
  auroraIslandActionBtn = new Border {
   Width = 32, Height = 32, CornerRadius = new CornerRadius(16),
   Background = ColorOf("#1EFFFFFF"), BorderBrush = ColorOf("#38FFFFFF"), BorderThickness = new Thickness(1),
   Cursor = Cursors.Hand, Child = new Viewbox { Width = 13, Height = 13, Child = actCanvas }
  };
  auroraIslandActionBtn.MouseLeftButtonUp += (s, e) => {
   if (activeIsland != null && activeIsland.HasPause) Post("music", "", "toggle");
   else if (activeIsland != null && activeIsland.HasStop) Post("silence");
   DismissAuroraIsland();
  };

  var g = new Grid { Margin = new Thickness(12, 8, 12, 8) };
  g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
  g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
  g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
  g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
  g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

  Grid.SetColumn(auroraIslandOrbImg, 0);
  var divider = new Border { Width = 1, Height = 34, Background = ColorOf("#3A8BE9FF"), Margin = new Thickness(9, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center };
  Grid.SetColumn(divider, 1);
  Grid.SetColumn(auroraIslandArtBox, 2);
  var textStack = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 10, 0) };
  textStack.Children.Add(auroraIslandTitle);
  textStack.Children.Add(auroraIslandSub);
  textStack.Children.Add(auroraIslandProgBg);
  Grid.SetColumn(textStack, 3);
  Grid.SetColumn(auroraIslandActionBtn, 4);

  g.Children.Add(auroraIslandOrbImg);
  g.Children.Add(divider);
  g.Children.Add(auroraIslandArtBox);
  g.Children.Add(textStack);
  g.Children.Add(auroraIslandActionBtn);

  auroraIslandCard = new Border {
   CornerRadius = new CornerRadius(33),
   BorderThickness = new Thickness(1.1),
   BorderBrush = ColorOf("#55A4EEFF"),
   Background = ColorOf("#CE16293D"),
   Child = g
  };
  auroraIslandWin = new Window {
   Title = "JARVIS 6.2 — Notification",
   WindowStyle = WindowStyle.None,
   ResizeMode = ResizeMode.NoResize,
   AllowsTransparency = true,
   Background = Brushes.Transparent,
   ShowInTaskbar = false,
   ShowActivated = false,
   Topmost = true,
   WindowStartupLocation = WindowStartupLocation.Manual,
   Width = 384,
   Height = 70,
   Content = auroraIslandCard
  };
  auroraIslandWin.MouseEnter += (s, e) => { auroraIslandTimer.Stop(); };
  auroraIslandWin.MouseLeave += (s, e) => { if (auroraIslandShown && (activeIsland == null || !activeIsland.HasStop)) { auroraIslandTimer.Interval = TimeSpan.FromMilliseconds(2200); auroraIslandTimer.Start(); } };
  auroraIslandWin.Closing += (s, e) => { if (!exiting && !closing) e.Cancel = true; };
 }

 T AGet<T>(string name) where T : class { return auroraRoot != null ? auroraRoot.FindName(name) as T : null; }

 void SyncAuroraOrbSources() {
  if (auroraHeroOrbImg != null && auroraHeroOrbImg.Source != auroraEngine.OrbBitmap) auroraHeroOrbImg.Source = auroraEngine.OrbBitmap;
  if (auroraCompactOrbImg != null && auroraCompactOrbImg.Source != auroraEngine.OrbBitmap) auroraCompactOrbImg.Source = auroraEngine.OrbBitmap;
  if (auroraIslandOrbImg != null && auroraIslandOrbImg.Source != auroraEngine.OrbBitmap) auroraIslandOrbImg.Source = auroraEngine.OrbBitmap;
  if (auroraHeroRibbonImg != null && auroraHeroRibbonImg.Source != auroraEngine.HeroRibbonBitmap) auroraHeroRibbonImg.Source = auroraEngine.HeroRibbonBitmap;
  if (auroraWaveImg != null && auroraWaveImg.Source != auroraEngine.WaveBitmap) auroraWaveImg.Source = auroraEngine.WaveBitmap;
 }

 void BindAuroraContextMenu(FrameworkElement el) {
  if (el == null) return;
  var cm = new ContextMenu();
  Action<string, Action> add = (lbl, act) => {
   var mi = new MenuItem { Header = lbl };
   mi.Click += (s, e) => act();
   cm.Items.Add(mi);
  };
  add("Stark Command Centre",Enter54);
  add("Cortex palette",()=>Show61("palette"));
  add("Daily summary",()=>ShowAuroraNotification("briefing",DateTime.Now.ToString("dddd, dd MMM"),Cap60(Plan541()+"  "+(Option("Weather")?Weather541():""),105)));
  add("Full briefing",()=>Show61("brief"));
  add("Open Expanded Panel", () => SetAuroraMode("expanded", false));
  add("Pin Expanded Panel", () => SetAuroraMode("pinned", false));
  add("Compact Floating Orb", () => SetAuroraMode("compact", false));
  cm.Items.Add(new Separator());
  add("Speak Now", Talk);
  add("Mute / Unmute Mic", ToggleMic);
  add("Silence Speech", () => Post("silence"));
  cm.Items.Add(new Separator());
  add("Reset Orb Position", ResetAuroraPosition);
  add("Aurora Settings", () => { SetAuroraMode("pinned", false); OpenAuroraSettings(); });
  add("Hide to System Tray", ParkAuroraToTray);
  add("Exit Jarvis", Quit);
  el.ContextMenu = cm;
 }

 void BindDragAndGestures(FrameworkElement target, Window win, string kind) {
  if (target == null || win == null) return;
  target.MouseLeftButtonDown += (s, e) => {
   if (e.ClickCount >= 2 && kind != "header") {
    auroraClickTimer.Stop();
    auroraLongPressTimer.Stop();
    isDraggingCompact = false;
    HandleOrbDoubleClick();
    e.Handled = true;
    return;
   }
   isDraggingCompact = true;
   dragMoved = false;
   longPressDone = false;
   dragTargetWin = win;
   dragStartScreen = Forms.Cursor.Position.ToPoint();
   dragWinStartX = win.Left;
   dragWinStartY = win.Top;
   target.CaptureMouse();
   if (kind != "header") auroraLongPressTimer.Start();
  };
  target.MouseMove += (s, e) => {
   if (!isDraggingCompact || e.LeftButton != MouseButtonState.Pressed || dragTargetWin == null) return;
   Point cur = Forms.Cursor.Position.ToPoint();
   double dx = cur.X - dragStartScreen.X, dy = cur.Y - dragStartScreen.Y;
   if (!dragMoved && (dx * dx + dy * dy) > 25.0) {
    dragMoved = true;
    auroraLongPressTimer.Stop();
    auroraClickTimer.Stop();
   }
   if (dragMoved) {
    double scaleX = 1.0, scaleY = 1.0;
    try {
     var src = PresentationSource.FromVisual(dragTargetWin);
     if (src != null && src.CompositionTarget != null) {
      scaleX = src.CompositionTarget.TransformToDevice.M11;
      scaleY = src.CompositionTarget.TransformToDevice.M22;
     }
    } catch { }
    dragTargetWin.Left = dragWinStartX + dx / Math.Max(0.5, scaleX);
    dragTargetWin.Top = dragWinStartY + dy / Math.Max(0.5, scaleY);
   }
  };
  target.MouseLeftButtonUp += (s, e) => {
   if (!isDraggingCompact) return;
   isDraggingCompact = false;
   auroraLongPressTimer.Stop();
   if (target.IsMouseCaptured) target.ReleaseMouseCapture();
   if (dragMoved) {
    SnapAndSaveFromWindow(dragTargetWin);
    return;
   }
   if (longPressDone || kind == "header") return;
   clickOrigin = kind;
   if (auroraDoubleClick != "none") {
    auroraClickTimer.Stop();
    auroraClickTimer.Start();
   } else {
    HandleOrbSingleClick(kind);
   }
  };
  target.MouseWheel += (s, e) => {
   if (!auroraScrollVol || !ready || kind == "header") return;
   try { Write(js.Serialize(new { kind = "volume", action = e.Delta > 0 ? "up" : "down" })); } catch { }
   e.Handled = true;
  };
 }

 void HandleOrbSingleClick(string origin) {
  MarkAuroraActivity();
  if (auroraSingleClick == "talk") Talk();
  else if (auroraSingleClick == "expand") SetAuroraMode(auroraMode == "compact" ? "expanded" : "compact", false);
 }

 void HandleOrbDoubleClick() {
  MarkAuroraActivity();
  if (auroraDoubleClick == "expand") SetAuroraMode(auroraMode == "compact" ? "expanded" : "compact", false);
  else if (auroraDoubleClick == "talk") Talk();
 }

 void HandleOrbLongPress() {
  MarkAuroraActivity();
  if (auroraLongPress == "mute") ToggleMic();
  else if (auroraLongPress == "silence") Post("silence");
 }

 Rect MonitorWorkAreaNear(Window refWin) {
  try {
   Forms.Screen scr = Forms.Screen.PrimaryScreen;
   if (refWin != null && !Double.IsNaN(refWin.Left)) {
    var pt = new System.Drawing.Point((int)(refWin.Left + refWin.Width * 0.5), (int)(refWin.Top + refWin.Height * 0.5));
    scr = Forms.Screen.FromPoint(pt);
   }
   var wa = scr.WorkingArea;
   double sx = 1.0, sy = 1.0;
   var src = PresentationSource.FromVisual(refWin ?? (Visual)this);
   if (src != null && src.CompositionTarget != null) {
    sx = Math.Max(0.5, src.CompositionTarget.TransformToDevice.M11);
    sy = Math.Max(0.5, src.CompositionTarget.TransformToDevice.M22);
   }
   return new Rect(wa.Left / sx, wa.Top / sy, wa.Width / sx, wa.Height / sy);
  } catch {
   return SystemParameters.WorkArea;
  }
 }

 void EnsureValidAnchor() {
  var wa = MonitorWorkAreaNear(auroraCompactWin);
  if (auroraAnchorX < wa.Left - 500 || auroraAnchorY < wa.Top - 500) {
   auroraAnchorX = wa.Right - auroraCompactDia - 30;
   auroraAnchorY = wa.Bottom - auroraCompactDia - 28;
  }
  auroraAnchorX = Math.Max(wa.Left + 8, Math.Min(wa.Right - auroraCompactDia - 8, auroraAnchorX));
  auroraAnchorY = Math.Max(wa.Top + 8, Math.Min(wa.Bottom - auroraCompactDia - 8, auroraAnchorY));
 }

 void SnapAndSaveFromWindow(Window w) {
  var wa = MonitorWorkAreaNear(w);
  double snapDist = 24.0;
  double cx = w.Left + w.ActualWidth * 0.5;
  double cy = w.Top + w.ActualHeight * 0.5;
  double nx = w == auroraCompactWin ? w.Left : (w.Left + w.ActualWidth - auroraCompactDia - 12);
  double ny = w == auroraCompactWin ? w.Top : (w.Top + w.ActualHeight - auroraCompactDia - 12);
  if (w != auroraCompactWin) {
   nx = Math.Max(wa.Left + 8, Math.Min(wa.Right - auroraCompactDia - 8, nx));
   ny = Math.Max(wa.Top + 8, Math.Min(wa.Bottom - auroraCompactDia - 8, ny));
  }
  if (auroraEdgeDock) {
   if (Math.Abs(w.Left - wa.Left) < snapDist) nx = wa.Left + 10;
   else if (Math.Abs((w.Left + w.ActualWidth) - wa.Right) < snapDist) nx = wa.Right - auroraCompactDia - 20;
   if (Math.Abs(w.Top - wa.Top) < snapDist) ny = wa.Top + 10;
   else if (Math.Abs((w.Top + w.ActualHeight) - wa.Bottom) < snapDist) ny = wa.Bottom - auroraCompactDia - 20;
  }
  auroraAnchorX = Math.Max(wa.Left + 4, Math.Min(wa.Right - auroraCompactDia - 4, nx));
  auroraAnchorY = Math.Max(wa.Top + 4, Math.Min(wa.Bottom - auroraCompactDia - 4, ny));
  PositionAuroraWindows();
  SaveAuroraPrefs();
 }

 void PositionAuroraWindows() {
  if (checking) return;
  EnsureValidAnchor();
  var wa = MonitorWorkAreaNear(auroraCompactWin);
  if (auroraCompactWin != null) {
   double cw = auroraCompactDia + 22;
   auroraCompactWin.Width = cw;
   auroraCompactWin.Height = cw;
   double lx = auroraAnchorX - 11;
   double ty = auroraAnchorY - 11;
   if (auroraEdgeHide && !auroraMouseOverCompact && auroraMode == "compact" && state == "idle") {
    auroraHiddenByEdge = true;
    if (Math.Abs(lx - wa.Left) < 34) lx = wa.Left - cw * 0.48;
    else if (Math.Abs(wa.Right - (lx + cw)) < 34) lx = wa.Right - cw * 0.52;
   } else {
    auroraHiddenByEdge = false;
   }
   auroraCompactWin.Left = lx;
   auroraCompactWin.Top = ty;
  }
  if (auroraPanelWin != null) {
   double pw = auroraPanelWin.Width;
   double ph = auroraPanelWin.ActualHeight > 120 ? auroraPanelWin.ActualHeight : 540;
   // Open toward desktop center cleanly and expand upward when anchored near bottom edge
   double px = Math.Max(wa.Left + 14, Math.Min(wa.Right - pw - 14, auroraAnchorX + auroraCompactDia - pw + 18));
   double py = Math.Max(wa.Top + 14, Math.Min(wa.Bottom - ph - 14, auroraAnchorY + auroraCompactDia - ph));
   auroraPanelWin.Left = px;
   auroraPanelWin.Top = py;
  }
  PositionIslandWindow();
 }

 void PositionIslandWindow() {
  if (checking || auroraIslandWin == null) return;
  var wa = MonitorWorkAreaNear(auroraCompactWin);
  double ix = Math.Max(wa.Left + 14, Math.Min(wa.Right - auroraIslandWin.Width - 16, auroraAnchorX + auroraCompactDia - auroraIslandWin.Width + 12));
  double iy;
  if (auroraPanelShown && auroraPanelWin != null && auroraPanelWin.IsVisible) {
   iy = Math.Max(wa.Top + 12, auroraPanelWin.Top - auroraIslandWin.Height - 10);
  } else {
   iy = Math.Max(wa.Top + 12, auroraAnchorY - auroraIslandWin.Height - 12);
   if (iy < wa.Top + 16) iy = Math.Min(wa.Bottom - auroraIslandWin.Height - 14, auroraAnchorY + auroraCompactDia + 12);
  }
  auroraIslandWin.Left = ix;
  auroraIslandWin.Top = iy;
 }

 void RevealFromEdge() {
  auroraHiddenByEdge = false;
  PositionAuroraWindows();
 }

 void ResetAuroraPosition() {
  var wa = MonitorWorkAreaNear(auroraCompactWin);
  auroraAnchorX = wa.Right - auroraCompactDia - 30;
  auroraAnchorY = wa.Bottom - auroraCompactDia - 28;
  auroraHiddenByEdge = false;
  PositionAuroraWindows();
  SaveAuroraPrefs();
 }

 void ShowAuroraSurface(bool startup) {
  if(!checking){return;}
  if(full54)Stop54();
  InitAuroraWindows();
  inTray = false; navHidden = false;
  if (IsVisible) Hide();
  if (starkWin != null && starkWin.IsVisible) { SetStarkRendering(false); starkWin.Hide(); }
  if (bubble != null && bubble.IsVisible) bubble.Hide();

  if (startup && auroraStartupAnim && !checking && !quiet) {
   auroraStartupRunning = true;
   auroraBootPhase = 0.0;
   auroraEngine.StartAssembly();
  }
  ApplyAuroraModeVisibility();
  PositionAuroraWindows();
  UpdateAuroraFps();
  if (auroraRenderTimer != null) auroraRenderTimer.Start();
  NotifyBridgeHudVis(true);
  if (ready && !checking) { Post("music"); try { Write(js.Serialize(new { kind = "devices" })); } catch { } }
  UpdateTray();
 }

 void SetAuroraMode(string modeName, bool fromWakeOrVoice) {
  if(!checking){return;}
  if(full54)return;
  if (modeName != "compact" && modeName != "expanded" && modeName != "pinned") return;
  if (fromWakeOrVoice && auroraMode == "pinned") {
   MarkAuroraActivity();
   return;
  }
  auroraMode = modeName;
  if (!fromWakeOrVoice) SaveAuroraPrefs();
  ApplyAuroraModeVisibility();
  PositionAuroraWindows();
  UpdateAuroraFps();
  if (auroraMode == "expanded") ScheduleAutoCollapse();
  else auroraCollapseTimer.Stop();
  UpdateTray();
 }

 void ApplyAuroraModeVisibility() {
  if(!checking){return;}
  if (auroraPanelWin == null || auroraCompactWin == null || navHidden || inTray) return;
  bool wantPanel = (auroraMode == "expanded" || auroraMode == "pinned");
  if (wantPanel) {
   if (auroraCompactWin.IsVisible) { auroraCompactWin.Hide(); auroraCompactShown = false; }
   if (!auroraPanelWin.IsVisible) {
    auroraPanelWin.Opacity = 0.0;
    auroraPanelWin.Show();
    auroraPanelShown = true;
    if (!quiet && !checking) {
     auroraPanelWin.BeginAnimation(UIElement.OpacityProperty, new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(230)));
    } else {
     auroraPanelWin.Opacity = 1.0;
    }
   }
  } else {
   if (auroraPanelWin.IsVisible) { auroraPanelWin.Hide(); auroraPanelShown = false; }
   if (!auroraCompactWin.IsVisible) {
    auroraCompactWin.Opacity = 0.0;
    auroraCompactWin.Show();
    auroraCompactShown = true;
    if (!quiet && !checking) {
     auroraCompactWin.BeginAnimation(UIElement.OpacityProperty, new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(210)));
    } else {
     auroraCompactWin.Opacity = 1.0;
    }
   }
  }
  if (auroraPinGlyph != null) {
   auroraPinGlyph.Stroke = ColorOf(auroraMode == "pinned" ? "#00E5FF" : "#A8BDCE");
   auroraPinGlyph.Fill = ColorOf(auroraMode == "pinned" ? "#4000E5FF" : "Transparent");
  }
  NotifyBridgeHudVis(true);
 }

 void ParkAuroraToTray() {
  if (closing) return;
  if (auroraSettingsOpenPane != "") CloseAuroraSettings();
  inTray = true;
  if (auroraRenderTimer != null) auroraRenderTimer.Stop();
  if (auroraCollapseTimer != null) auroraCollapseTimer.Stop();
  if (auroraPanelWin != null && auroraPanelWin.IsVisible) { auroraPanelWin.Hide(); auroraPanelShown = false; }
  if (auroraCompactWin != null && auroraCompactWin.IsVisible) { auroraCompactWin.Hide(); auroraCompactShown = false; }
  DismissAuroraIsland();
  NotifyBridgeHudVis(false);
  UpdateTray();
 }

 void MarkAuroraActivity() {
  if (auroraMode == "expanded") ScheduleAutoCollapse();
 }

 void ScheduleAutoCollapse() {
  if (auroraCollapseTimer == null) return;
  auroraCollapseTimer.Stop();
  if (!auroraAutoCollapse || auroraMode != "expanded") return;
  auroraCollapseTimer.Interval = TimeSpan.FromSeconds(Math.Max(4, auroraCollapseSec));
  auroraCollapseTimer.Start();
 }

 bool ShouldCollapseNow() {
  if (!auroraAutoCollapse || auroraMode != "expanded") return false;
  if (auroraMouseOverPanel || auroraSettingsOpenPane != "") return false;
  if (auroraInputBox != null && (auroraInputBox.IsFocused || auroraInputBox.Text.Length > 0)) return false;
  if (state == "listening" || state == "thinking" || state == "speaking" || state == "executing" || state == "wake" || state == "wake_detected") return false;
  if (auroraTaskItems.Count > 0 && auroraTaskCard != null && auroraTaskCard.Visibility == Visibility.Visible) return false;
  return true;
 }

 string EffectiveVisualState() {
  if (failed || !String.IsNullOrEmpty(hudErrorMsg)) return "error";
  if (!ready && auroraStartupRunning) return "idle";
  if (ready == false && (state == "offline" || error != "")) return "disconnected";
  if (state == "listening" || state == "thinking" || state == "speaking" || state == "executing") return state;
  if (DateTime.UtcNow < wakePulseUntil) return "wake";
  if (!mic) return "muted";
  if (auroraMusicViz && playing && !String.IsNullOrEmpty(track)) return "music";
  return "idle";
 }

 void UpdateAuroraFps() {
  if (auroraRenderTimer == null) return;
  string vst = EffectiveVisualState();
  bool active = (vst == "listening" || vst == "speaking" || vst == "wake" || vst == "thinking" || vst == "executing" || (vst == "music" && pulse > 0.03));
  int targetMs;
  if (quiet || auroraPerfMode == "battery") {
   targetMs = active ? 45 : 95;
  } else if (auroraPerfMode == "balanced" || auroraMaxFps == 30) {
   targetMs = active ? 33 : (auroraPanelShown ? 55 : 75);
  } else if (auroraPerfMode == "high") {
   targetMs = active ? 16 : (auroraPanelShown ? 33 : 55);
  } else {
   // Auto adaptive frame rates per Section 17
   targetMs = active ? 16 : (auroraPanelShown ? 48 : 72);
  }
  if(!active&&!auroraPanelShown)targetMs=Math.Max(targetMs,115);
  if ((int)auroraRenderTimer.Interval.TotalMilliseconds != targetMs) {
   auroraRenderTimer.Interval = TimeSpan.FromMilliseconds(targetMs);
  }
 }

 void OnAuroraRenderTick(object sender, EventArgs e) {
  if (!auroraEnabled || inTray || navHidden) return;
  bool anyVis = (auroraPanelWin != null && auroraPanelWin.IsVisible) || (auroraCompactWin != null && auroraCompactWin.IsVisible) || (auroraIslandWin != null && auroraIslandWin.IsVisible);
  if (!anyVis) return;

  var sw = Stopwatch.StartNew();
  pulse += (level - pulse) * 0.28;
  level *= 0.85;
  if (!hasLatestBands || (DateTime.UtcNow - latestBandsAt).TotalMilliseconds > 280) {
   auroraEngine.PushAudioBands(null, pulse);
  } else {
   auroraEngine.PushAudioBands(latestAudioBands, pulse);
  }

  if (auroraStartupRunning) {
   auroraBootPhase += auroraRenderTimer.Interval.TotalSeconds / 1.75;
   auroraEngine.SetStartupProgress(auroraBootPhase);
   if (auroraBootText != null) {
    auroraBootText.Text = !ready ? "Initialising neural link..." : (auroraBootPhase < 0.9 ? "Synchronising core" : "SYSTEM ONLINE");
   }
   if (auroraBootPhase >= 1.0 && ready) {
    auroraStartupRunning = false;
    if (auroraBootText != null) auroraBootText.Text = "";
   }
  }

  int tierCap = auroraParticleTier == "low" ? 2000 : auroraParticleTier == "balanced" ? 4200 : 5800;
  if (auroraPerfMode == "battery") tierCap = Math.Min(tierCap, 2000);
  else if (avgFrameRenderMs > 28.0) tierCap = Math.Max(1800, (int)(tierCap * 0.72));

  bool compactOnly = !auroraPanelShown && auroraCompactShown;
  int targetOrbSize = compactOnly ? Math.Max(110, auroraCompactDia * 2) : 280;
  if (auroraEngine.ResizeOrb(targetOrbSize, targetOrbSize)) SyncAuroraOrbSources();

  auroraEngine.StepAndRender(
   EffectiveVisualState(),
   pulse,
   auroraPanelShown,
   auroraPanelShown,
   compactOnly,
   compactOnly ? Math.Min(3200, tierCap) : tierCap
  );

  sw.Stop();
  avgFrameRenderMs = avgFrameRenderMs * 0.88 + sw.Elapsed.TotalMilliseconds * 0.12;
  UpdateAuroraFps();
 }

 void ApplyAuroraVisualPrefs() {
  auroraEngine.GlowIntensity = auroraGlow;
  auroraEngine.AnimIntensity = auroraAnim;
  auroraEngine.AccentHex = auroraAccentHex;
  auroraEngine.AdaptiveColors = auroraAdaptiveColors;
  auroraEngine.MusicVizEnabled = auroraMusicViz;
  auroraEngine.ActiveParticleCount = auroraParticleTier == "low" ? 2000 : auroraParticleTier == "balanced" ? 4200 : 5800;

  if (auroraPanelWin != null) {
   auroraPanelWin.Topmost = auroraTopmost;
   auroraPanelWin.Width = 404 * Math.Max(0.88, Math.Min(1.18, auroraOrbScale));
   if (auroraHeroOrbImg != null) {
    double od = 212 * Math.Max(0.85, Math.Min(1.25, auroraOrbScale));
    auroraHeroOrbImg.Width = od;
    auroraHeroOrbImg.Height = od;
   }
   byte alphaByte = (byte)Math.Max(110, Math.Min(248, (int)Math.Round(auroraPanelAlpha * 255.0)));
   if (auroraOuterBorder != null) {
    var lg = new LinearGradientBrush { StartPoint = new Point(0, 0), EndPoint = new Point(0.4, 1) };
    lg.GradientStops.Add(new GradientStop(Color.FromArgb(alphaByte, 11, 30, 51), 0.0));
    lg.GradientStops.Add(new GradientStop(Color.FromArgb(alphaByte, 8, 21, 37), 0.55));
    lg.GradientStops.Add(new GradientStop(Color.FromArgb((byte)Math.Min(255, alphaByte + 12), 7, 20, 34), 1.0));
    lg.Freeze();
    auroraOuterBorder.Background = lg;
    auroraOuterBorder.BorderBrush = ColorOf("#46" + auroraAccentHex.Substring(1));
   }
  }
  if (auroraCompactWin != null) auroraCompactWin.Topmost = auroraTopmost;
 }

 void SyncAuroraUi() {
  if (auroraPanelWin == null) return;
  string vs = EffectiveVisualState();
  string accent = "#00E5FF";
  string label = "Idle";
  if (vs == "error") { accent = "#FF667A"; label = String.IsNullOrEmpty(error) ? "Attention needed" : error; }
  else if (vs == "disconnected") { accent = "#94A3B8"; label = "Disconnected"; }
  else if (vs == "wake") { accent = "#00E5FF"; label = "Wake detected"; }
  else if (vs == "listening") { accent = "#00E5FF"; label = "Listening"; }
  else if (vs == "thinking") { accent = "#A78BFA"; label = "Thinking"; }
  else if (vs == "speaking") { accent = "#00F5D4"; label = "Speaking"; }
  else if (vs == "executing") { accent = "#FFB347"; label = "Executing"; }
  else if (vs == "muted") { accent = "#94A3B8"; label = "Mic muted"; }
  else if (vs == "music") { accent = "#00F5D4"; label = "Music active"; }
  else { accent = "#8BE9FF"; label = !ready ? (voice == "loading" ? "Warming up voice" : "Connecting...") : "Idle"; }

  auroraStateText.Text = label;
  auroraStateText.Foreground = ColorOf(accent);
  auroraStateDot.Fill = ColorOf(accent);
  auroraStateBadge.BorderBrush = ColorOf("#48" + accent.Substring(1));
  auroraStateBadge.Background = ColorOf("#20" + accent.Substring(1));

  auroraReconnectBtn.Visibility = (failed || vs == "disconnected") ? Visibility.Visible : Visibility.Collapsed;
  auroraStopSpeechBtn.Visibility = (vs == "speaking" || vs == "listening" || vs == "executing") ? Visibility.Visible : Visibility.Collapsed;
  if (auroraConnText != null) auroraConnText.Text = !ready ? "Linking backend" : (String.IsNullOrEmpty(model) ? provider : model);
  if (auroraMicGlyph != null) auroraMicGlyph.Stroke = ColorOf(mic ? "#071A2D" : "#94A3B8");

  SyncAuroraConversation();
  SyncAuroraMusic();
  SyncAuroraTelemetry();
  SyncAuroraTaskCard();
 }

 void SyncAuroraConversation() {
  if (auroraChatList == null) return;
  auroraChatList.Children.Clear();
  if (!String.IsNullOrEmpty(sttPartial) && state == "listening") {
   auroraChatList.Children.Add(new TextBlock {
    Text = "\u201C" + sttPartial + "\u201D",
    FontSize = 14 * auroraFontScale, FontWeight = FontWeights.Medium, Foreground = ColorOf("#F5FAFF"),
    TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 2, 0, 4)
   });
  }
  int start = Math.Max(0, history.Count - 4);
  if (start >= history.Count && String.IsNullOrEmpty(sttPartial)) {
   string promptHint = !String.IsNullOrEmpty(hudErrorMsg) ? hudErrorMsg : (ready ? (wake ? "Say \u201CHey Jarvis\u201D or type a request below." : "Click the Orb or type below.") : "Starting Jarvis Mark II...");
   auroraChatList.Children.Add(new TextBlock {
    Text = promptHint, FontSize = 13 * auroraFontScale, Foreground = ColorOf("#A8BDCE"),
    TextWrapping = TextWrapping.Wrap
   });
   return;
  }
  for (int i = start; i < history.Count; i++) {
   var row = history[i];
   bool isUser = row[0] == "You", isAlert = row[0] == "Alert";
   var tb = new TextBox {
    Text = (isUser ? "\u201C" + row[1] + "\u201D" : row[1]),
    IsReadOnly = true, BorderThickness = new Thickness(0), Background = Brushes.Transparent,
    TextWrapping = TextWrapping.Wrap, Padding = new Thickness(0), Margin = new Thickness(0, 2, 0, 4),
    FontSize = (isUser ? 13.5 : 13.0) * auroraFontScale,
    FontWeight = isUser ? FontWeights.Medium : FontWeights.Normal,
    Foreground = ColorOf(isAlert ? "#FF8A9A" : isUser ? "#F5FAFF" : "#B5CADB")
   };
   auroraChatList.Children.Add(tb);
  }
  if (auroraChatScroll != null) auroraChatScroll.ScrollToEnd();
 }

 void SyncAuroraMusic() {
  if (auroraMusicCard == null) return;
  bool hasTrack = auroraMusicVisible && !String.IsNullOrEmpty(track);
  auroraMusicCard.Visibility = hasTrack ? Visibility.Visible : Visibility.Collapsed;
  if (!hasTrack) {
   auroraEngine.ClearMusicPalette();
   return;
  }
  auroraMusicTitle.Text = track;
  auroraMusicArtist.Text = String.IsNullOrEmpty(artist) ? (String.IsNullOrEmpty(mediaAppName) ? "Media" : mediaAppName) : artist;
  if (auroraPlayGlyph != null) auroraPlayGlyph.Data = Geometry.Parse(playing ? "M7,5 H10.5 V19 H7 Z M13.5,5 H17 V19 H13.5 Z" : "M8,5 L19,12 L8,19 Z");

  int curPos = Math.Max(0, mediaPosS), curDur = Math.Max(0, mediaDurS);
  auroraPosText.Text = TimeSpan.FromSeconds(curPos).ToString(curPos >= 3600 ? @"h\:mm\:ss" : @"m\:ss", CultureInfo.InvariantCulture);
  auroraDurText.Text = curDur > 0 ? TimeSpan.FromSeconds(curDur).ToString(curDur >= 3600 ? @"h\:mm\:ss" : @"m\:ss", CultureInfo.InvariantCulture) : "--:--";
  double trackW = auroraSeekTrack.ActualWidth > 40 ? auroraSeekTrack.ActualWidth : 330.0;
  double frac = curDur > 0 ? Math.Max(0.0, Math.Min(1.0, (double)curPos / curDur)) : 0.0;
  auroraSeekFill.Width = trackW * frac;
 }

 void SetAuroraAlbumArt(string b64) {
  if (!auroraAlbumArt || String.IsNullOrEmpty(b64)) {
   currentAlbumBitmap = null;
   if (auroraAlbumImgFill != null) auroraAlbumImgFill.Background = Brushes.Transparent;
   if (auroraAlbumPlaceholder != null) auroraAlbumPlaceholder.Visibility = Visibility.Visible;
   auroraEngine.ClearMusicPalette();
   return;
  }
  try {
   byte[] bytes = Convert.FromBase64String(b64);
   var bi = new BitmapImage();
   bi.BeginInit();
   bi.StreamSource = new MemoryStream(bytes);
   bi.CacheOption = BitmapCacheOption.OnLoad;
   bi.DecodePixelWidth = 128;
   bi.EndInit();
   bi.Freeze();
   currentAlbumBitmap = bi;
   if (auroraAlbumImgFill != null) {
    auroraAlbumImgFill.Background = new ImageBrush(bi) { Stretch = Stretch.UniformToFill };
    if (auroraAlbumPlaceholder != null) auroraAlbumPlaceholder.Visibility = Visibility.Collapsed;
   }
   if (auroraMusicPalette) {
    Color p, s;
    AuroraOrbEngine.ExtractAlbumPalette(bi, out p, out s);
    auroraEngine.SetMusicPalette(p, s);
   }
  } catch { }
 }

 void SyncAuroraTelemetry() {
  if (auroraTelemCard == null) return;
  auroraCpuText.Text = telCpu >= 0 ? String.Format(CultureInfo.InvariantCulture, "CPU {0:0}%", telCpu) : "CPU --";
  auroraGpuText.Text = telGpu >= 0 ? String.Format(CultureInfo.InvariantCulture, "{0} {1:0}%", auroraTelGpuLabel, telGpu) : "GPU --";
  auroraRamText.Text = telRam >= 0 ? String.Format(CultureInfo.InvariantCulture, "RAM {0:0}%", telRam) : "RAM --";
  auroraBatText.Text = telBatPct >= 0 ? (telBatPct + "%" + (telBatPlug ? "+" : "")) : "AC";
  auroraBatText.Foreground = ColorOf(telBatPct >= 0 && telBatPct <= 20 && !telBatPlug ? "#FF667A" : "#C8DCEB");
 }

 void SyncAuroraTaskCard() {
  if (auroraTaskCard == null) return;
  bool showTask = auroraTaskItems.Count > 0 && (state == "executing" || state == "thinking");
  auroraTaskCard.Visibility = showTask ? Visibility.Visible : Visibility.Collapsed;
  if (!showTask) return;
  auroraTaskTitle.Text = String.IsNullOrEmpty(auroraCurrentTaskTitle) ? "Running task" : auroraCurrentTaskTitle;
  auroraTaskSteps.Children.Clear();
  int start = Math.Max(0, auroraTaskItems.Count - 5);
  for (int i = start; i < auroraTaskItems.Count; i++) {
   var it = auroraTaskItems[i];
   string st = it[0], lbl = it[1];
   string icon = st == "done" ? "\u2713" : st == "active" ? "\u25CF" : "\u25CB";
   string col = st == "done" ? "#00F5D4" : st == "active" ? "#FFB347" : "#6F8CA6";
   var row = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 1.5, 0, 1.5) };
   row.Children.Add(new TextBlock { Text = icon, FontSize = 11.5, Foreground = ColorOf(col), Width = 16, FontWeight = FontWeights.Bold });
   row.Children.Add(new TextBlock { Text = lbl, FontSize = 11.8, Foreground = ColorOf(st == "pending" ? "#7C97B0" : "#E6F2FC"), TextTrimming = TextTrimming.CharacterEllipsis });
   auroraTaskSteps.Children.Add(row);
  }
 }

 void RecordAuroraToolStep(string toolName, string appName) {
  foreach (var item in auroraTaskItems) if (item[0] == "active") item[0] = "done";
  string nice = FormatToolActionLabel(toolName, appName);
  auroraTaskItems.Add(new[] { "active", nice });
  if (auroraTaskItems.Count > 10) auroraTaskItems.RemoveAt(0);
  SyncAuroraTaskCard();
  if (auroraMode == "compact" && auroraNotifications) {
   ShowAuroraNotification("task", String.IsNullOrEmpty(auroraCurrentTaskTitle) ? "Executing" : auroraCurrentTaskTitle, nice, Math.Min(0.92, auroraTaskItems.Count * 0.25), false, true);
  }
 }

 void MarkAuroraTaskCompleted() {
  if (auroraTaskItems.Count == 0) return;
  foreach (var item in auroraTaskItems) item[0] = "done";
  SyncAuroraTaskCard();
  Later(1200, () => {
   if (state == "idle") {
    auroraTaskItems.Clear();
    SyncAuroraTaskCard();
   }
  });
 }

 void MarkAuroraTaskStopped() {
  auroraTaskItems.Clear();
  SyncAuroraTaskCard();
  ShowAuroraNotification("warn", "Task stopped", "Execution cancelled by user", -1, false, false);
 }

 static string FormatToolActionLabel(string tool, string app) {
  if(tool=="open_url")return String.IsNullOrEmpty(app)?"Opening a webpage":"Opening "+app;
  if(tool=="act_on_screen_reference")return "Selecting the requested result";
  string cleanTool = (tool ?? "").Replace("_", " ").Trim();
  if (cleanTool.Length > 1) cleanTool = Char.ToUpperInvariant(cleanTool[0]) + cleanTool.Substring(1);
  return String.IsNullOrEmpty(app) ? cleanTool : (cleanTool + " (" + app + ")");
 }

 void SendFromAurora() {
  if (auroraInputBox == null) return;
  string t = auroraInputBox.Text.Trim();
  if (t.Length == 0) { auroraInputBox.Focus(); return; }
  if (!ready) { if (failed) Start(); return; }
  auroraCurrentTaskTitle = t.Length > 48 ? t.Substring(0, 45) + "..." : t;
  auroraTaskItems.Clear();
  PassFocus(); Post("chat", t);
  auroraInputBox.Clear(); auroraInputBox.Focus();
  MarkAuroraActivity();
 }

 void ShowAuroraNotification(string kind, string title, string sub, double progress = -1, bool hasPause = false, bool hasStop = false) {
  if(!checking){return;}
  if (full54 || !auroraNotifications || checking || navHidden || inTray) return;
  if (auroraMode == "expanded" && kind == "info") return; // avoid duplicating inline panel messages
  if ((state == "listening" || state == "speaking") && kind != "task") return;

  string sig = kind + "|" + title + "|" + sub;
  if (sig == lastIslandSig && (DateTime.UtcNow - lastIslandSigAt).TotalSeconds < 6 && progress < 0) return;
  lastIslandSig = sig;
  lastIslandSigAt = DateTime.UtcNow;

  var item = new AuroraNotifItem {
   Kind = kind, Title = title, Subtitle = sub, Progress = progress,
   Art = (kind == "music" ? currentAlbumBitmap : null), HasPause = hasPause, HasStop = hasStop,
   QueuedAt = DateTime.UtcNow
  };
  if (auroraIslandShown && activeIsland != null && kind == activeIsland.Kind) {
   PresentAuroraIsland(item);
   return;
  }
  if (auroraIslandShown && kind != "task") {
   if (auroraIslandQueue.Count < 6) auroraIslandQueue.Enqueue(item);
   return;
  }
  PresentAuroraIsland(item);
 }

 void PresentAuroraIsland(AuroraNotifItem item) {
  if(!checking){return;}
  if (auroraIslandWin == null || item == null) return;
  activeIsland = item;
  auroraIslandTitle.Text = item.Title ?? "";
  auroraIslandSub.Text = item.Subtitle ?? "";
  if (item.Art != null && auroraAlbumArt) {
   auroraIslandArtBox.Background = new ImageBrush(item.Art) { Stretch = Stretch.UniformToFill };
   auroraIslandBadgeBox.Visibility = Visibility.Collapsed;
  } else {
   auroraIslandArtBox.Background = ColorOf(item.Kind == "task" ? "#26FFB347" : item.Kind == "warn" ? "#26FF667A" : "#1800E5FF");
   auroraIslandBadgeBox.Visibility = Visibility.Visible;
   if (item.Kind == "music") {
    auroraIslandBadgeGlyph.Data = Geometry.Parse("M9,18 V5 L21,3 V16 M9,18 A3,3 0 1 1 3,18 A3,3 0 0 1 9,18");
    auroraIslandBadgeGlyph.Stroke = ColorOf("#00F5D4");
   } else if (item.Kind == "task") {
    auroraIslandBadgeGlyph.Data = Geometry.Parse("M13,2 L4,14 H12 L11,22 L20,10 H12 Z");
    auroraIslandBadgeGlyph.Stroke = ColorOf("#FFB347");
   } else if (item.Kind == "warn") {
    auroraIslandBadgeGlyph.Data = Geometry.Parse("M12,4 L21,19 H3 Z M12,10 V14 M12,17 V17.5");
    auroraIslandBadgeGlyph.Stroke = ColorOf("#FF667A");
   } else {
    auroraIslandBadgeGlyph.Data = Geometry.Parse("M5,12 L10,17 L19,7");
    auroraIslandBadgeGlyph.Stroke = ColorOf("#00F5D4");
   }
  }
  if (item.Progress >= 0.0) {
   auroraIslandProgBg.Visibility = Visibility.Visible;
   auroraIslandProgFill.Width = 220.0 * Math.Max(0.05, Math.Min(1.0, item.Progress));
  } else {
   auroraIslandProgBg.Visibility = Visibility.Collapsed;
  }
  if (item.HasPause) {
   auroraIslandActionGlyph.Data = Geometry.Parse("M8,6 H10.5 V18 H8 Z M13.5,6 H16 V18 H13.5 Z");
   auroraIslandActionBtn.BorderBrush = ColorOf("#448BE9FF");
  } else if (item.HasStop) {
   auroraIslandActionGlyph.Data = Geometry.Parse("M7,7 H17 V17 H7 Z");
   auroraIslandActionBtn.BorderBrush = ColorOf("#88FFB347");
  } else {
   auroraIslandActionGlyph.Data = Geometry.Parse("M7,7 L17,17 M17,7 L7,17");
   auroraIslandActionBtn.BorderBrush = ColorOf("#38FFFFFF");
  }
  PositionIslandWindow();
  if (!auroraIslandWin.IsVisible) {
   auroraIslandWin.Opacity = 0;
   auroraIslandWin.Show();
   auroraIslandShown = true;
   if (!quiet && !checking) auroraIslandWin.BeginAnimation(UIElement.OpacityProperty, new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(210)));
   else auroraIslandWin.Opacity = 1;
  }
  auroraIslandTimer.Stop();
  if (!item.HasStop) {
   auroraIslandTimer.Interval = TimeSpan.FromSeconds(Math.Max(2, auroraNotifSec));
   auroraIslandTimer.Start();
  }
 }

 void DismissAuroraIsland() {
  if (auroraIslandWin != null && auroraIslandWin.IsVisible) {
   auroraIslandWin.Hide();
  }
  auroraIslandShown = false;
  activeIsland = null;
  if (auroraIslandQueue.Count > 0 && !navHidden && !inTray) {
   PresentAuroraIsland(auroraIslandQueue.Dequeue());
  }
 }

 void OpenAuroraSettings() {
  auroraSettingsOpenPane = "Settings";
  auroraSettingsShade.Visibility = Visibility.Visible;
  RebuildAuroraSettingsUi();
 }

 void CloseAuroraSettings() {
  auroraSettingsOpenPane = "";
  auroraSettingsShade.Visibility = Visibility.Collapsed;
  ScheduleAutoCollapse();
 }

 void RebuildAuroraSettingsUi() {
  if (auroraSettingsBody == null) return;
  var tabsWrap = AGet<WrapPanel>("AuroraSettingsTabs");
  if (tabsWrap != null) {
   tabsWrap.Children.Clear();
   foreach (string tab in new[] { "Appearance", "Behaviour", "Interaction", "Music", "Performance", "General" }) {
    string cur = tab;
    bool sel = auroraSettingsTab == cur;
    var b = new Button {
     Content = cur, Margin = new Thickness(0, 0, 6, 5), Padding = new Thickness(9, 4, 9, 4),
     FontSize = 11.5, Foreground = ColorOf(sel ? "#071A2D" : "#A8BDCE"),
     Background = ColorOf(sel ? "#00E5FF" : "#1D0E2640"),
     BorderBrush = ColorOf(sel ? "#00E5FF" : "#358BE9FF"), BorderThickness = new Thickness(0.9), Cursor = Cursors.Hand
    };
    b.Click += (s, e) => { auroraSettingsTab = cur; RebuildAuroraSettingsUi(); };
    tabsWrap.Children.Add(b);
   }
  }
  auroraSettingsBody.Children.Clear();

  AButton("Stark Command Centre",Enter54);
  if (auroraSettingsTab == "Appearance") {
   ASegment("Particle Density", new[] { "High", "Balanced", "Low" }, auroraParticleTier == "balanced" ? 1 : auroraParticleTier == "low" ? 2 : 0, i => { auroraParticleTier = i == 1 ? "balanced" : i == 2 ? "low" : "high"; ApplyAuroraVisualPrefs(); SaveAuroraPrefs(); });
   ASlider("Expanded Orb Scale", auroraOrbScale, 0.85, 1.20, v => { auroraOrbScale = v; ApplyAuroraVisualPrefs(); PositionAuroraWindows(); SaveAuroraPrefs(); });
   ASlider("Compact Orb Size", auroraCompactDia, 72, 112, v => { auroraCompactDia = (int)Math.Round(v); PositionAuroraWindows(); SaveAuroraPrefs(); }, false);
   ASlider("Glow Intensity", auroraGlow, 0.35, 1.30, v => { auroraGlow = v; ApplyAuroraVisualPrefs(); SaveAuroraPrefs(); });
   ASlider("Animation Speed", auroraAnim, 0.35, 1.30, v => { auroraAnim = v; ApplyAuroraVisualPrefs(); SaveAuroraPrefs(); });
   ASlider("Glass Opacity", auroraPanelAlpha, 0.55, 0.96, v => { auroraPanelAlpha = v; ApplyAuroraVisualPrefs(); SaveAuroraPrefs(); });
   ASlider("Text Scale", auroraFontScale, 0.85, 1.20, v => { auroraFontScale = v; SyncAuroraUi(); SaveAuroraPrefs(); });
   ASegment("Accent Colour", new[] { "Cyan", "Aqua", "Ice", "Violet" }, auroraAccentHex == "#00F5D4" ? 1 : auroraAccentHex == "#8BE9FF" ? 2 : auroraAccentHex == "#A78BFA" ? 3 : 0, i => { auroraAccentHex = i == 1 ? "#00F5D4" : i == 2 ? "#8BE9FF" : i == 3 ? "#A78BFA" : "#00E5FF"; ApplyAuroraVisualPrefs(); SaveAuroraPrefs(); });
   AToggle("Adaptive State Colours", auroraAdaptiveColors, b => { auroraAdaptiveColors = b; ApplyAuroraVisualPrefs(); SaveAuroraPrefs(); });
  } else if (auroraSettingsTab == "Behaviour") {
   ASegment("Display Mode", new[] { "Compact", "Expanded", "Pinned" }, auroraMode == "expanded" ? 1 : auroraMode == "pinned" ? 2 : 0, i => { SetAuroraMode(i == 1 ? "expanded" : i == 2 ? "pinned" : "compact", false); });
   AToggle("Always On Top", auroraTopmost, b => { auroraTopmost = b; ApplyAuroraVisualPrefs(); SaveAuroraPrefs(); });
   AToggle("Auto-Collapse Panel", auroraAutoCollapse, b => { auroraAutoCollapse = b; ScheduleAutoCollapse(); SaveAuroraPrefs(); });
   ASlider("Collapse Delay (sec)", auroraCollapseSec, 4, 20, v => { auroraCollapseSec = (int)Math.Round(v); ScheduleAutoCollapse(); SaveAuroraPrefs(); }, false);
   AToggle("Magnetic Edge Docking", auroraEdgeDock, b => { auroraEdgeDock = b; SaveAuroraPrefs(); });
   AToggle("Edge Auto-Hide in Compact", auroraEdgeHide, b => { auroraEdgeHide = b; PositionAuroraWindows(); SaveAuroraPrefs(); });
   AToggle("Startup Particle Assembly", auroraStartupAnim, b => { auroraStartupAnim = b; SaveAuroraPrefs(); });
   AToggle("Remember Position", auroraRememberPos, b => { auroraRememberPos = b; SaveAuroraPrefs(); });
  } else if (auroraSettingsTab == "Interaction") {
   ASegment("Single Left Click", new[] { "Speak", "Expand", "Off" }, auroraSingleClick == "expand" ? 1 : auroraSingleClick == "none" ? 2 : 0, i => { auroraSingleClick = i == 1 ? "expand" : i == 2 ? "none" : "talk"; SaveAuroraPrefs(); });
   ASegment("Double Left Click", new[] { "Expand", "Speak", "Off" }, auroraDoubleClick == "talk" ? 1 : auroraDoubleClick == "none" ? 2 : 0, i => { auroraDoubleClick = i == 1 ? "talk" : i == 2 ? "none" : "expand"; SaveAuroraPrefs(); });
   ASegment("Long Press", new[] { "Mute Mic", "Silence", "Off" }, auroraLongPress == "silence" ? 1 : auroraLongPress == "none" ? 2 : 0, i => { auroraLongPress = i == 1 ? "silence" : i == 2 ? "none" : "mute"; SaveAuroraPrefs(); });
   AToggle("Scroll Wheel Adjusts Volume", auroraScrollVol, b => { auroraScrollVol = b; SaveAuroraPrefs(); });
   AToggle("Dynamic Notification Island", auroraNotifications, b => { auroraNotifications = b; SaveAuroraPrefs(); });
   ASlider("Notification Time (sec)", auroraNotifSec, 2, 8, v => { auroraNotifSec = (int)Math.Round(v); SaveAuroraPrefs(); }, false);
  } else if (auroraSettingsTab == "Music") {
   AToggle("Show Integrated Music Player", auroraMusicVisible, b => { auroraMusicVisible = b; SyncAuroraMusic(); SaveAuroraPrefs(); });
   AToggle("Display Album Artwork", auroraAlbumArt, b => { auroraAlbumArt = b; Post("music"); SaveAuroraPrefs(); });
   AToggle("Adaptive Album Colours", auroraMusicPalette, b => { auroraMusicPalette = b; Post("music"); SaveAuroraPrefs(); });
   AToggle("Audio Visualisation Pulse", auroraMusicViz, b => { auroraMusicViz = b; ApplyAuroraVisualPrefs(); SaveAuroraPrefs(); });
  } else if (auroraSettingsTab == "Performance") {
   ASegment("Quality Profile", new[] { "Auto", "High", "Balanced", "Battery" }, auroraPerfMode == "high" ? 1 : auroraPerfMode == "balanced" ? 2 : auroraPerfMode == "battery" ? 3 : 0, i => { auroraPerfMode = i == 1 ? "high" : i == 2 ? "balanced" : i == 3 ? "battery" : "auto"; UpdateAuroraFps(); SaveAuroraPrefs(); });
   ASegment("Maximum Frame Rate", new[] { "60 FPS", "30 FPS" }, auroraMaxFps == 30 ? 1 : 0, i => { auroraMaxFps = i == 1 ? 30 : 60; UpdateAuroraFps(); SaveAuroraPrefs(); });
   AToggle("Reduced Motion", quiet, b => { quiet = b; Save(); UpdateAuroraFps(); });
   AButton("Legacy Interface: Open Classic Panel", () => { auroraEnabled = false; SaveAuroraPrefs(); auroraPanelWin.Hide(); RestoreOrbOnly(); });
  } else {
   auroraSettingsBody.Children.Add(new TextBlock {
    Text = "JARVIS 6.2 Aurora  \u00B7  Provider: " + (String.IsNullOrEmpty(provider) ? "--" : provider) + " (" + model + ")",
    FontSize = 12, Foreground = ColorOf("#A8BDCE"), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 4, 0, 10)
   });
   AButton("Reset Orb Position", () => { ResetAuroraPosition(); CloseAuroraSettings(); });
   AButton("Reset Aurora UI Preferences", () => {
    try { File.Delete(auroraPrefPath); } catch { }
    auroraParticleTier = "high"; auroraGlow = 0.95; auroraAnim = 1.0; auroraPanelAlpha = 0.84;
    auroraFontScale = 1.0; auroraOrbScale = 1.0; auroraCompactDia = 92; auroraAccentHex = "#00E5FF";
    ResetAuroraPosition(); ApplyAuroraVisualPrefs(); SaveAuroraPrefs(); RebuildAuroraSettingsUi();
   });
   AButton("Open Backend Logs Folder", () => {
    string lp = System.IO.Path.Combine(root, "logs");
    if (Directory.Exists(lp)) try { Process.Start("explorer.exe", lp); } catch { }
   });
   AButton("Restart Engine", () => { CloseAuroraSettings(); Start(); });
   AButton("Quit Jarvis", Quit);
  }
 }

 void AToggle(string label, bool val, Action<bool> set) {
  var b = new Button {
   Content = (val ? "\u2713  " : "\u25CB  ") + label, HorizontalContentAlignment = HorizontalAlignment.Left,
   Margin = new Thickness(0, 0, 0, 6), Padding = new Thickness(11, 7, 11, 7), FontSize = 12,
   Foreground = ColorOf(val ? "#F5FAFF" : "#A8BDCE"),
   Background = ColorOf(val ? "#2400E5FF" : "#160B1E30"),
   BorderBrush = ColorOf(val ? "#5500E5FF" : "#288BE9FF"), BorderThickness = new Thickness(0.9), Cursor = Cursors.Hand
  };
  b.Click += (s, e) => { set(!val); RebuildAuroraSettingsUi(); };
  auroraSettingsBody.Children.Add(b);
 }

 void ASegment(string title, string[] opts, int sel, Action<int> pick) {
  auroraSettingsBody.Children.Add(new TextBlock { Text = title, FontSize = 11.5, Foreground = ColorOf("#A8BDCE"), Margin = new Thickness(0, 4, 0, 4) });
  var g = new Grid { Margin = new Thickness(0, 0, 0, 8) };
  for (int i = 0; i < opts.Length; i++) {
   int idx = i;
   g.ColumnDefinitions.Add(new ColumnDefinition());
   var b = new Button {
    Content = opts[i], Margin = new Thickness(2), Padding = new Thickness(6, 5, 6, 5), FontSize = 11.5,
    Foreground = ColorOf(i == sel ? "#071A2D" : "#D6EAFA"),
    Background = ColorOf(i == sel ? "#00E5FF" : "#1B0C2036"),
    BorderBrush = ColorOf(i == sel ? "#00E5FF" : "#2D8BE9FF"), BorderThickness = new Thickness(0.8), Cursor = Cursors.Hand
   };
   b.Click += (s, e) => { pick(idx); RebuildAuroraSettingsUi(); };
   Grid.SetColumn(b, i);
   g.Children.Add(b);
  }
  auroraSettingsBody.Children.Add(g);
 }

 void ASlider(string label, double val, double min, double max, Action<double> set, bool pct = true) {
  var d = new DockPanel { Margin = new Thickness(0, 2, 0, 8) };
  d.Children.Add(new TextBlock { Text = label, Width = 148, FontSize = 11.5, Foreground = ColorOf("#A8BDCE") });
  var read = new TextBlock {
   Text = pct ? ((val * 100).ToString("0") + "%") : val.ToString("0"),
   Width = 42, TextAlignment = TextAlignment.Right, FontSize = 11.5, Foreground = ColorOf("#8BE9FF")
  };
  DockPanel.SetDock(read, Dock.Right); d.Children.Add(read);
  var sl = new Slider { Minimum = min, Maximum = max, Value = val, SmallChange = 0.05, LargeChange = 0.1 };
  sl.ValueChanged += (s, e) => {
   read.Text = pct ? ((sl.Value * 100).ToString("0") + "%") : sl.Value.ToString("0");
   set(sl.Value);
  };
  d.Children.Add(sl);
  auroraSettingsBody.Children.Add(d);
 }

 void AButton(string label, Action act) {
  var b = new Button {
   Content = label, HorizontalContentAlignment = HorizontalAlignment.Left,
   Margin = new Thickness(0, 0, 0, 6), Padding = new Thickness(11, 7, 11, 7), FontSize = 12,
   Foreground = ColorOf("#E6F4FF"), Background = ColorOf("#1C0C2036"), BorderBrush = ColorOf("#358BE9FF"),
   BorderThickness = new Thickness(0.9), Cursor = Cursors.Hand
  };
  b.Click += (s, e) => act();
  auroraSettingsBody.Children.Add(b);
 }

 void HandleAuroraBridgeEvent(string kind, Dict d) {
  if (!auroraEnabled) return;
  if (kind == "wake_pulse") {
   wakePulseUntil = DateTime.UtcNow.AddMilliseconds(720);
   auroraEngine.TriggerWakePulse();
   if (auroraMode == "compact") SetAuroraMode("expanded", true);
   SyncAuroraUi();
  } else if (kind == "level") {
   var bs = d.ContainsKey("bands") ? d["bands"] as System.Collections.IEnumerable : null;
   if (bs != null) {
    int idx = 0;
    foreach (var x in bs) {
     if (idx >= latestAudioBands.Length) break;
     try { latestAudioBands[idx++] = (float)Convert.ToDouble(x, CultureInfo.InvariantCulture); } catch { }
    }
    if (idx > 0) { hasLatestBands = true; latestBandsAt = DateTime.UtcNow; }
   }
  } else if (kind == "state") {
   if (state == "listening" && auroraMode == "compact") SetAuroraMode("expanded", true);
   else if (state == "idle") {
    MarkAuroraTaskCompleted();
    ScheduleAutoCollapse();
   }
   UpdateAuroraFps();
   SyncAuroraUi();
  } else if (kind == "tool") {
   RecordAuroraToolStep(Val(d, "name"), Val(d, "app"));
  } else if (kind == "heard") {
   auroraCurrentTaskTitle = message.Length > 48 ? message.Substring(0, 45) + "..." : message;
   auroraTaskItems.Clear();
   MarkAuroraActivity();
   SyncAuroraUi();
  } else if (kind == "reply") {
   MarkAuroraTaskCompleted();
   ScheduleAutoCollapse();
   SyncAuroraUi();
  } else if (kind == "alert") {
   string lvl = Val(d, "level");
   ShowAuroraNotification(lvl == "warning" || lvl == "error" ? "warn" : "success", lvl == "alarm" ? "Alarm" : "Notification", message);
   SyncAuroraUi();
  } else if (kind == "notice") {
   ShowAuroraNotification("info", "Jarvis", Val(d, "text"));
  } else if (kind == "telemetry") {
   double g;
   if (double.TryParse(Val(d, "gpu_igpu"), NumberStyles.Float, CultureInfo.InvariantCulture, out g)) auroraTelGpuIgpu = g;
   if (double.TryParse(Val(d, "gpu_dgpu"), NumberStyles.Float, CultureInfo.InvariantCulture, out g)) auroraTelGpuDgpu = g;
   string gl = Val(d, "gpu_label"); if (!String.IsNullOrEmpty(gl)) auroraTelGpuLabel = gl;
   SyncAuroraTelemetry();
  } else if (kind == "music") {
   if (d.ContainsKey("art")) SetAuroraAlbumArt(Val(d, "art"));
   if (!String.IsNullOrEmpty(track) && playing && auroraMode == "compact") {
    ShowAuroraNotification("music", "Now playing", track + (String.IsNullOrEmpty(artist) ? "" : " \u00B7 " + artist), -1, true, false);
   }
   SyncAuroraMusic();
  } else if (kind == "ready") {
   if (auroraStartupRunning && ready) {
    auroraBootPhase = 0.85;
   }
   ShowAuroraNotification("info", "System Online", "Connected to " + (String.IsNullOrEmpty(provider) ? "Mark II" : provider));
   SyncAuroraUi();
  } else if (kind == "nav_hide") {
   HandleAuroraNavHide();
  } else if (kind == "nav_show") {
   HandleAuroraNavShow();
  } else if (kind == "show") {
   ShowAuroraSurface(false);
  } else if (kind == "hide") {
   ParkAuroraToTray();
  } else if (kind == "toggle") {
   if (inTray) ShowAuroraSurface(false);
   else SetAuroraMode(auroraMode == "compact" ? "expanded" : "compact", false);
  } else {
   SyncAuroraUi();
  }
 }

 void HandleAuroraNavHide() {
  lastNavAuroraSurface = inTray ? "tray" : (auroraPanelShown ? "panel" : (auroraCompactShown ? "compact" : ""));
  navHidden = true;
  if (auroraRenderTimer != null) auroraRenderTimer.Stop();
  if (auroraPanelWin != null && auroraPanelWin.IsVisible) { auroraPanelWin.Hide(); auroraPanelShown = false; }
  if (auroraCompactWin != null && auroraCompactWin.IsVisible) { auroraCompactWin.Hide(); auroraCompactShown = false; }
  DismissAuroraIsland();
  NotifyBridgeHudVis(false);
 }

 void HandleAuroraNavShow() {
  if (!navHidden) return;
  navHidden = false;
  string p = lastNavAuroraSurface;
  lastNavAuroraSurface = "";
  if (p == "tray" || String.IsNullOrEmpty(p)) {
   inTray = true;
   UpdateTray();
   return;
  }
  ShowAuroraSurface(false);
 }

 void ShutdownAurora() {
  try { if (auroraRenderTimer != null) auroraRenderTimer.Stop(); } catch { }
  try { if (auroraCollapseTimer != null) auroraCollapseTimer.Stop(); } catch { }
  try { if (auroraLongPressTimer != null) auroraLongPressTimer.Stop(); } catch { }
  try { if (auroraClickTimer != null) auroraClickTimer.Stop(); } catch { }
  try { if (auroraIslandTimer != null) auroraIslandTimer.Stop(); } catch { }
  if (auroraIslandWin != null) { try { auroraIslandWin.Close(); } catch { } auroraIslandWin = null; }
  if (auroraCompactWin != null) { try { auroraCompactWin.Close(); } catch { } auroraCompactWin = null; }
  if (auroraPanelWin != null) { try { auroraPanelWin.Close(); } catch { } auroraPanelWin = null; }
 }
}

