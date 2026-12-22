using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Text;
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

partial class JarvisOrb {
 // ---- 5.2.2 Stark HUD & Extended State ----
 string displayMode = "stark";      // "stark" | "orb"
 string starkTheme = "stark_cyan";  // stark_cyan | mark_gold | arctic_white | stealth_cobalt
 string animIntensity = "high";     // high | balanced | low
 double hudScale = 1.0, glowIntensity = 0.85, hudOpacity = 0.96;
 bool startupAnim = true, perfMode = false;

 Window starkWin;
 Grid starkRoot, starkBootOverlay;
 StackPanel starkChatStack, starkActionFeed, starkModalActions, starkModalStack;
 ScrollViewer starkChatScroll;
 TextBox starkInput;
 TextBlock starkClock, starkDate, starkUptime, starkProvModel, starkNet, starkLatency, starkSysOnline;
 TextBlock starkCoreTitle, starkCoreDetail, starkExecBadge, starkTask, starkActiveApp, starkActiveTool;
 TextBlock starkErrorText, starkSttText, starkVoiceSub, starkMicState, starkInputHint;
 TextBlock starkMediaApp, starkMediaTitle, starkMediaArtist, starkMediaPos, starkMediaDur, starkVolText;
 TextBlock starkTelCpu, starkTelRam, starkTelGpu, starkTelNet, starkTelBat, starkModalTitle;
 ProgressBar starkExecProg, starkMediaProg, starkTelCpuBar, starkTelRamBar, starkTelGpuBar, starkTelNetBar, starkTelBatBar;
 Border starkErrorBox, starkSttBox, starkLeftPanel, starkRightIntel, starkRightTelem, starkRightMedia, starkTopBar, starkBottomBar;
 Grid starkModalShade;
 Image starkAlbumArt;
 Slider starkVolSlider;
 Button starkBtnStop, starkBtnSpeak, starkBtnMicMute, starkBtnPlayPause, starkBtnShuffle, starkBtnVolMute;
 Ellipse starkSysDot, starkAiDot, starkMicDot;
 Rectangle starkScanBar;
 TranslateTransform scanLineTrans;
 ScaleTransform starkContentScale;
 StarkCoreEngine starkCore;
 DispatcherTimer starkClockTimer, starkBootTimer, starkRenderTimer;
 Stopwatch starkBootWatch;
 bool starkBootPlaying, suppressVolSlider;
 [System.Runtime.InteropServices.DllImport("kernel32.dll")]
 static extern bool SetProcessWorkingSetSize(IntPtr hProcess, IntPtr dwMinimumWorkingSetSize, IntPtr dwMaximumWorkingSetSize);
 static void TrimMemory() {
  try { GC.Collect(2, GCCollectionMode.Optimized); SetProcessWorkingSetSize(Process.GetCurrentProcess().Handle, (IntPtr)(-1), (IntPtr)(-1)); } catch { }
 }
 string starkPane = "";
 string navPriorSurface = ""; // "stark" | "orb_main" | "orb_mini" | "tray"

 // Backend telemetry & intelligence cache
 double telCpu = -1, telRam = -1, telRamUsed = 0, telRamTot = 0, telGpu = -1, telNetKbps = -1;
 int telBatPct = -1, telUptimeS = 0, sysVol = -1, lastLatencyMs = 0;
 bool telBatPlug = false, sysMuted = false, netOnline = true;
 string activeFgApp = "", activeTask = "Standby — awaiting directive", activeTool = "--", hudErrorMsg = "", sttPartial = "";
 string mediaAppName = "Apple Music", mediaArtCachedKey = "";
 int mediaPosS = 0, mediaDurS = 0, execProgress = 0;
 readonly List<string[]> actionTrace = new List<string[]>(); // [time, text, status]
 readonly List<Dict> providerRows = new List<Dict>();
 readonly List<string> micDevices = new List<string>();
 readonly List<Dict> voiceCatalog = new List<Dict>();
 string currentMicDev = "", currentVoiceId = "";
 string interruptedReturnState = "";
 DateTime interruptedUntil = DateTime.MinValue;
 bool convSessionActive = false, dndEnabled = false;
 int convSessionTurns = 0;
 string hubTab = "api";
 Dict lastApiUsage = null, lastHubData = null;
 Border starkSessionPill;
 TextBlock starkSessionText;

 void ReadStarkPrefs(Dict d) {
  string dm = Val(d, "displayMode"); if (dm == "stark" || dm == "orb") displayMode = dm;
  string th = Val(d, "starkTheme"); if (th == "stark_cyan" || th == "mark_gold" || th == "arctic_white" || th == "stealth_cobalt") starkTheme = th;
  string ai = Val(d, "animIntensity"); if (ai == "high" || ai == "balanced" || ai == "low") animIntensity = ai;
  if (d.ContainsKey("startupAnim")) startupAnim = True(d, "startupAnim");
  if (d.ContainsKey("perfMode")) perfMode = True(d, "perfMode");
  double v;
  if (double.TryParse(Val(d, "hudScale"), NumberStyles.Float, CultureInfo.InvariantCulture, out v) && v >= 0.8 && v <= 1.25) hudScale = v;
  if (double.TryParse(Val(d, "glowIntensity"), NumberStyles.Float, CultureInfo.InvariantCulture, out v) && v >= 0.25 && v <= 1.3) glowIntensity = v;
  if (double.TryParse(Val(d, "hudOpacity"), NumberStyles.Float, CultureInfo.InvariantCulture, out v) && v >= 0.65 && v <= 1.0) hudOpacity = v;
 }

 T SGet<T>(string name) where T : class { return starkRoot != null ? starkRoot.FindName(name) as T : null; }

 Rect TargetScreenBounds() {
  try {
   var scr = Forms.Screen.FromHandle(new System.Windows.Interop.WindowInteropHelper(this).Handle);
   var b = scr.Bounds;
   var src = PresentationSource.FromVisual(this);
   double sx = src != null && src.CompositionTarget != null ? src.CompositionTarget.TransformToDevice.M11 : 1.0;
   double sy = src != null && src.CompositionTarget != null ? src.CompositionTarget.TransformToDevice.M22 : 1.0;
   if (sx <= 0) sx = 1.0;
   if (sy <= 0) sy = 1.0;
   return new Rect(b.Left / sx, b.Top / sy, b.Width / sx, b.Height / sy);
  } catch {
   return new Rect(0, 0, SystemParameters.PrimaryScreenWidth, SystemParameters.PrimaryScreenHeight);
  }
 }

 void EnsureStarkWindow() {
  if (starkWin != null) return;
  starkRoot = (Grid)System.Windows.Markup.XamlReader.Parse(Read("starkview"));
  // AllowsTransparency=False enables pure Direct3D Hardware Tier-2 compositing (avoids full-screen DWM software blitting)
  starkWin = new Window {
   Title = "J.A.R.V.I.S. 5.2.5 — Stark Interface",
   WindowStyle = WindowStyle.None,
   ResizeMode = ResizeMode.NoResize,
   AllowsTransparency = false,
   Background = new SolidColorBrush(Color.FromRgb(3, 6, 12)),
   ShowInTaskbar = !checking,
   ShowActivated = !checking,
   WindowStartupLocation = WindowStartupLocation.Manual,
   Content = starkRoot
  };
  if (checking) { starkWin.Left = -20000; starkWin.Top = 0; starkWin.Width = 1280; starkWin.Height = 720; }

  // Bind element references
  starkChatScroll = SGet<ScrollViewer>("StarkChatScroll");
  starkChatStack = SGet<StackPanel>("StarkChatList");
  starkActionFeed = SGet<StackPanel>("HudActionFeed");
  starkModalStack = SGet<StackPanel>("HudModalContents");
  starkModalActions = SGet<StackPanel>("HudModalActions");
  starkModalShade = SGet<Grid>("StarkModalShade");
  starkBootOverlay = SGet<Grid>("StarkBootOverlay");
  starkInput = SGet<TextBox>("HudInputBox");
  starkInputHint = SGet<TextBlock>("HudInputHint");
  starkClock = SGet<TextBlock>("HudClockText");
  starkDate = SGet<TextBlock>("HudDateText");
  starkUptime = SGet<TextBlock>("HudUptimeText");
  starkProvModel = SGet<TextBlock>("HudProviderModelText");
  starkNet = SGet<TextBlock>("HudNetStatusText");
  starkLatency = SGet<TextBlock>("HudLatencyText");
  starkSysOnline = SGet<TextBlock>("SysOnlineText");
  starkCoreTitle = SGet<TextBlock>("HudCoreStateTitle");
  starkCoreDetail = SGet<TextBlock>("HudCoreStateDetail");
  starkExecBadge = SGet<TextBlock>("HudExecStatusBadge");
  starkTask = SGet<TextBlock>("HudTaskText");
  starkActiveApp = SGet<TextBlock>("HudActiveAppText");
  starkActiveTool = SGet<TextBlock>("HudActiveToolText");
  starkErrorText = SGet<TextBlock>("HudErrorText");
  starkSttText = SGet<TextBlock>("HudSttText");
  starkVoiceSub = SGet<TextBlock>("HudVoiceSubText");
  starkMicState = SGet<TextBlock>("HudMicStateText");
  starkMediaApp = SGet<TextBlock>("HudMediaAppText");
  starkMediaTitle = SGet<TextBlock>("HudMediaTitle");
  starkMediaArtist = SGet<TextBlock>("HudMediaArtist");
  starkMediaPos = SGet<TextBlock>("HudMediaPos");
  starkMediaDur = SGet<TextBlock>("HudMediaDur");
  starkVolText = SGet<TextBlock>("HudVolText");
  starkTelCpu = SGet<TextBlock>("TelCpuText");
  starkTelRam = SGet<TextBlock>("TelRamText");
  starkTelGpu = SGet<TextBlock>("TelGpuText");
  starkTelNet = SGet<TextBlock>("TelNetText");
  starkTelBat = SGet<TextBlock>("TelBatText");
  starkModalTitle = SGet<TextBlock>("HudModalTitle");
  starkExecProg = SGet<ProgressBar>("HudExecProgress");
  starkMediaProg = SGet<ProgressBar>("HudMediaProgress");
  starkTelCpuBar = SGet<ProgressBar>("TelCpuBar");
  starkTelRamBar = SGet<ProgressBar>("TelRamBar");
  starkTelGpuBar = SGet<ProgressBar>("TelGpuBar");
  starkTelNetBar = SGet<ProgressBar>("TelNetBar");
  starkTelBatBar = SGet<ProgressBar>("TelBatBar");
  starkErrorBox = SGet<Border>("HudErrorBox");
  starkSttBox = SGet<Border>("HudSttBox");
  starkLeftPanel = SGet<Border>("LeftCommsPanel");
  starkRightIntel = SGet<Border>("RightIntelPanel");
  starkRightTelem = SGet<Border>("RightTelemPanel");
  starkRightMedia = SGet<Border>("RightMediaPanel");
  starkTopBar = SGet<Border>("TopHudBar");
  starkBottomBar = SGet<Border>("BottomHudBar");
  starkAlbumArt = SGet<Image>("HudAlbumArt");
  starkVolSlider = SGet<Slider>("HudVolSlider");
  starkBtnStop = SGet<Button>("BtnHudStop");
  starkBtnSpeak = SGet<Button>("BtnHudSpeak");
  starkBtnMicMute = SGet<Button>("BtnHudMicMute");
  starkBtnPlayPause = SGet<Button>("BtnHudPlayPause");
  starkBtnShuffle = SGet<Button>("BtnHudShuffle");
  starkBtnVolMute = SGet<Button>("BtnHudVolMute");
  starkSysDot = SGet<Ellipse>("SysOnlineDot");
  starkAiDot = SGet<Ellipse>("AiConnDot");
  starkMicDot = SGet<Ellipse>("HudMicDot");
  starkSessionPill = SGet<Border>("HudSessionPill");
  starkSessionText = SGet<TextBlock>("HudSessionText");

  var contentGrid = SGet<Grid>("StarkHudContent");
  starkContentScale = new ScaleTransform(hudScale, hudScale);
  contentGrid.LayoutTransform = starkContentScale;

  starkCore = new StarkCoreEngine(SGet<Grid>("StarkCoreHost"), SGet<Canvas>("StarkWaveCanvas"));
  BuildStarkBackdrop();
  ApplyStarkTheme();

  // Wire controls
  SGet<Grid>("StarkCoreHost").MouseLeftButtonUp += (s, e) => Talk();
  SGet<Button>("BtnHudHub").Click += (s, e) => { OpenStarkModal("Command Hub"); RequestHubData(hubTab); };
  SGet<Button>("BtnModeOrb").Click += (s, e) => SwitchDisplayMode("orb");
  SGet<Button>("BtnModeTray").Click += (s, e) => ParkAllToTray();
  SGet<Button>("BtnHudAlarms").Click += (s, e) => OpenStarkModal(AlarmTitle);
  SGet<Button>("BtnHudMobile").Click += (s, e) => OpenStarkModal(MobileTitle);
  SGet<Button>("BtnHudSettings").Click += (s, e) => OpenStarkModal("Settings");
  SGet<Button>("BtnHudMin").Click += (s, e) => {
   starkWin.WindowState = WindowState.Minimized;
   SetStarkRendering(false);
   NotifyBridgeHudVis(false);
  };
  SGet<Button>("BtnHudClose").Click += (s, e) => {
   if (closeToTray && HasTray) ParkAllToTray(); else Quit();
  };
  SGet<Button>("BtnHudClearChat").Click += (s, e) => { if (ready) Post("clear"); };
  SGet<Button>("BtnHudTalk").Click += (s, e) => Talk();
  starkBtnMicMute.Click += (s, e) => ToggleMic();
  starkBtnSpeak.Click += (s, e) => {
   speak = !speak; Save(); Update(); StarkSyncAll();
  };
  starkBtnSend(SGet<Button>("BtnHudSend"));
  starkBtnStop.Click += (s, e) => {
   Post("silence");
   TriggerInterruptedVisual();
  };

  // Media buttons & volume
  SGet<Button>("BtnHudPrev").Click += (s, e) => Post("music", "", "previous");
  starkBtnPlayPause.Click += (s, e) => Post("music", "", "toggle");
  SGet<Button>("BtnHudNext").Click += (s, e) => Post("music", "", "next");
  starkBtnShuffle.Click += (s, e) => Post("music", "", "shuffle");
  SGet<Button>("BtnHudOpenMusic").Click += (s, e) => OpenStarkModal("Apple Music");
  starkBtnVolMute.Click += (s, e) => {
   if (!ready) return;
   try { Write(js.Serialize(new { kind = "volume", action = "mute", mute = !sysMuted })); } catch { }
  };
  starkVolSlider.ValueChanged += (s, e) => {
   if (suppressVolSlider || !ready || !starkVolSlider.IsMouseCaptureWithin) return;
   try { Write(js.Serialize(new { kind = "volume", action = "set", value = (int)Math.Round(starkVolSlider.Value) })); } catch { }
  };
  starkVolSlider.PreviewMouseLeftButtonUp += (s, e) => {
   if (!ready) return;
   try { Write(js.Serialize(new { kind = "volume", action = "set", value = (int)Math.Round(starkVolSlider.Value) })); } catch { }
  };

  // Modal controls
  SGet<Button>("BtnHudModalClose").Click += (s, e) => CloseStarkModal();
  starkModalShade.MouseLeftButtonDown += (s, e) => { if (e.OriginalSource == starkModalShade) CloseStarkModal(); };

  // Input events
  starkInput.TextChanged += (s, e) => {
   starkInputHint.Visibility = starkInput.Text.Length == 0 ? Visibility.Visible : Visibility.Hidden;
  };
  starkInput.KeyDown += (s, e) => {
   if (e.Key == Key.Enter) { SendFromStark(); e.Handled = true; }
  };
  starkBootOverlay.MouseLeftButtonUp += (s, e) => FinishBootOverlay();
  starkWin.PreviewKeyDown += (s, e) => {
   if (starkBootPlaying && (e.Key == Key.Escape || e.Key == Key.Space || e.Key == Key.Enter)) {
    FinishBootOverlay(); e.Handled = true; return;
   }
   if (e.Key == Key.Escape) {
    if (starkPane != "") { CloseStarkModal(); e.Handled = true; }
    else { Post("silence"); TriggerInterruptedVisual(); e.Handled = true; }
   } else if (e.Key == Key.F11) {
    SwitchDisplayMode("orb"); e.Handled = true;
   } else if (e.Key == Key.OemComma && Keyboard.Modifiers == ModifierKeys.Control) {
    OpenStarkModal("Settings"); e.Handled = true;
   }
  };
  starkWin.StateChanged += (s, e) => {
   bool vis = starkWin.IsVisible && starkWin.WindowState != WindowState.Minimized && !navHidden;
   SetStarkRendering(vis);
   NotifyBridgeHudVis(vis || (bubble != null && bubble.IsVisible));
  };
  starkWin.Closing += (s, e) => {
   if (!exiting && !closing) {
    e.Cancel = true;
    if (closeToTray && HasTray) ParkAllToTray(); else Quit();
   }
  };

  starkClockTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
  starkClockTimer.Tick += (s, e) => UpdateStarkClock();
  starkRenderTimer = new DispatcherTimer(DispatcherPriority.Render) { Interval = TimeSpan.FromMilliseconds(50) };
  starkRenderTimer.Tick += OnStarkFrame;
 }

 void starkBtnSend(Button b) { b.Click += (s, e) => SendFromStark(); }

 void SendFromStark() {
  string t = starkInput.Text.Trim();
  if (t.Length == 0) { starkInput.Focus(); return; }
  if (!ready) { if (failed) Talk(); return; }
  if (t.IndexOf("sk-omni_", StringComparison.OrdinalIgnoreCase) >= 0) {
   starkInput.Clear(); OpenStarkModal("OmniGPT"); return;
  }
  activeTask = t.Length > 72 ? t.Substring(0, 69) + "..." : t;
  execProgress = 18;
  PassFocus(); Post("chat", t);
  starkInput.Clear(); starkInput.Focus();
  StarkSyncIntel();
 }

 void BuildStarkBackdrop() {
  var bg = SGet<Canvas>("StarkBgCanvas");
  bg.Children.Clear();
  // Faint technical line grid across canvas (lightweight static Path + 1 drifting scan bar)
  var geo = new StreamGeometry();
  using (var ctx = geo.Open()) {
   for (int x = 0; x <= 1920; x += 120) { ctx.BeginFigure(new Point(x, 0), false, false); ctx.LineTo(new Point(x, 1080), true, false); }
   for (int y = 0; y <= 1080; y += 120) { ctx.BeginFigure(new Point(0, y), false, false); ctx.LineTo(new Point(1920, y), true, false); }
  }
  geo.Freeze();
  bg.Children.Add(new System.Windows.Shapes.Path {
   Data = geo, Stroke = new SolidColorBrush(Color.FromArgb(18, 0, 210, 255)), StrokeThickness = 0.7
  });
  scanLineTrans = new TranslateTransform(0, 0);
  starkScanBar = new Rectangle {
   Width = 2560, Height = 2, IsHitTestVisible = false, Visibility = Visibility.Collapsed,
   Fill = new SolidColorBrush(Color.FromArgb(46, 0, 232, 255)), RenderTransform = scanLineTrans
  };
  bg.Children.Add(starkScanBar);
 }

 void ApplyStarkTheme() {
  if (starkCore == null || starkRoot == null) return;
  starkCore.AnimIntensity = animIntensity;
  starkCore.PerfMode = perfMode;
  starkCore.ReduceMotion = quiet;
  starkCore.RebuildTheme(starkTheme, glowIntensity);
  var p = starkCore.Palette;
  if (starkContentScale != null) { starkContentScale.ScaleX = hudScale; starkContentScale.ScaleY = hudScale; }
  byte panelA = (byte)Math.Round(255 * Math.Max(0.45, Math.Min(0.96, hudOpacity * 0.58)));
  var pFill = new SolidColorBrush(Color.FromArgb(panelA, 5, 16, 29)); pFill.Freeze();
  foreach (var bd in new[] { starkLeftPanel, starkRightIntel, starkRightTelem, starkRightMedia, starkTopBar, starkBottomBar }) {
   if (bd == null) continue;
   bd.BorderBrush = p.PanelBorder;
   if (bd != starkTopBar && bd != starkBottomBar) bd.Background = pFill;
  }
 }

 void SetStarkRendering(bool active) {
  if (starkClockTimer != null) { if (active) starkClockTimer.Start(); else starkClockTimer.Stop(); }
  if (starkRenderTimer != null) {
   if (active) {
    UpdateStarkFrameRate();
    starkRenderTimer.Start();
   } else {
    starkRenderTimer.Stop();
   }
  }
 }

 void UpdateStarkFrameRate() {
  if (starkRenderTimer == null) return;
  bool activeAudio = (state == "listening" || state == "speaking" || state == "interrupted" || pulse > 0.03);
  bool activeBusy = (state == "thinking" || state == "executing" || !String.IsNullOrEmpty(hudErrorMsg));
  int ms = perfMode ? (activeAudio ? 33 : 80) : (activeAudio ? 16 : activeBusy ? 30 : 66); // 60 FPS active / 33 FPS busy / 15 FPS idle
  if ((int)starkRenderTimer.Interval.TotalMilliseconds != ms) starkRenderTimer.Interval = TimeSpan.FromMilliseconds(ms);
  if (starkScanBar != null) {
   var want = (!quiet && !perfMode && (activeAudio || activeBusy)) ? Visibility.Visible : Visibility.Collapsed;
   if (starkScanBar.Visibility != want) starkScanBar.Visibility = want;
  }
 }

 void OnStarkFrame(object sender, EventArgs e) {
  if (starkWin == null || !starkWin.IsVisible || starkWin.WindowState == WindowState.Minimized || (starkPane != "" && perfMode)) return;
  string visualState = state;
  if (interruptedReturnState != "" && DateTime.UtcNow < interruptedUntil) visualState = "interrupted";
  else interruptedReturnState = "";
  UpdateStarkFrameRate();
  if (starkCore.Step(visualState, pulse, !String.IsNullOrEmpty(hudErrorMsg) || failed)) {
   if (starkScanBar != null && starkScanBar.Visibility == Visibility.Visible) {
    double y = (scanLineTrans.Y + (visualState == "executing" ? 4.5 : 1.8)) % 1080.0;
    scanLineTrans.Y = y;
   }
  }
 }

 void TriggerInterruptedVisual() {
  interruptedReturnState = state;
  interruptedUntil = DateTime.UtcNow.AddMilliseconds(520);
  if (starkWin != null && starkWin.IsVisible) StarkSyncCoreBanner();
 }

 void NotifyBridgeHudVis(bool visible) {
  if (!ready || engine == null) return;
  try { Write(js.Serialize(new { kind = "hud_vis", visible })); } catch { }
 }

 void ShowStark(bool skipBoot = false) {
  if(!checking){Enter54();return;}
  EnsureStarkWindow();
  inTray = false; manualPin = false; navHidden = false;
  if (IsVisible) Hide();
  UpdateOverlay();
  var b = TargetScreenBounds();
  if (!checking) {
   starkWin.Left = b.Left; starkWin.Top = b.Top;
   starkWin.Width = b.Width; starkWin.Height = b.Height;
  }
  starkWin.WindowState = WindowState.Normal;
  if (!starkWin.IsVisible) starkWin.Show();
  if (!checking) { starkWin.Activate(); starkInput.Focus(); }
  UpdateStarkClock();
  StarkSyncAll();
  SetStarkRendering(true);
  NotifyBridgeHudVis(true);
  if (ready && !checking) { Post("music"); try { Write(js.Serialize(new { kind = "devices" })); } catch { } }
  if (!skipBoot && startupAnim && !checking && !quiet) StartBootSequence();
  else { starkBootOverlay.Visibility = Visibility.Collapsed; starkBootPlaying = false; }
  UpdateTray();
 }

 void StartBootSequence() {
  starkBootPlaying = true;
  starkBootOverlay.Opacity = 1.0;
  starkBootOverlay.Visibility = Visibility.Visible;
  var t1 = SGet<TextBlock>("BootTitleText");
  var t2 = SGet<TextBlock>("BootMainText");
  var bar = SGet<ProgressBar>("BootProgressBar");
  var logT = SGet<TextBlock>("BootLogText");
  t1.Opacity = 0; t2.Opacity = 0; bar.Value = 0;
  starkBootWatch = Stopwatch.StartNew();
  if (starkBootTimer != null) starkBootTimer.Stop();
  starkBootTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(35) };
  starkBootTimer.Tick += (s, e) => {
   double el = starkBootWatch.Elapsed.TotalSeconds;
   double pct = Math.Min(100.0, (el / 2.7) * 100.0);
   bar.Value = pct;
   if (el > 0.25) t1.Opacity = Math.Min(1.0, (el - 0.25) / 0.45);
   if (el > 0.55) t2.Opacity = Math.Min(1.0, (el - 0.55) / 0.45);
   string provLabel = String.IsNullOrEmpty(provider) ? "INITIALIZING" : provider.ToUpperInvariant();
   string modLabel = String.IsNullOrEmpty(model) ? "LINKING..." : model;
   if (el < 0.7) logT.Text = "[STAGE 1/4] OPTICAL SCAN & HOLOGRAPHIC GRID CALIBRATION...";
   else if (el < 1.35) logT.Text = "[STAGE 2/4] MARK II ENGINE: " + (ready ? "ONLINE" : "CONNECTING...") + " // PROVIDER: " + provLabel;
   else if (el < 2.05) logT.Text = "[STAGE 3/4] ACTIVE MODEL: " + modLabel + " // VOICE: " + voice.ToUpperInvariant();
   else logT.Text = "[STAGE 4/4] STARK INTERFACE SYSTEMS NOMINAL. WELCOME BACK, SIR.";
   if (el >= 2.75) FinishBootOverlay();
  };
  starkBootTimer.Start();
 }

 void FinishBootOverlay() {
  starkBootPlaying = false;
  if (starkBootTimer != null) { starkBootTimer.Stop(); starkBootTimer = null; }
  if (starkBootOverlay == null) return;
  if (quiet || checking) { starkBootOverlay.Visibility = Visibility.Collapsed; return; }
  var fade = new DoubleAnimation(starkBootOverlay.Opacity, 0, TimeSpan.FromMilliseconds(260));
  fade.Completed += (s, e) => { if (!starkBootPlaying) starkBootOverlay.Visibility = Visibility.Collapsed; starkInput.Focus(); TrimMemory(); };
  starkBootOverlay.BeginAnimation(UIElement.OpacityProperty, fade);
 }

 public void SwitchDisplayMode(string targetMode) {
  if(!checking){if(targetMode=="stark")Enter54();else TrayOnly632();return;}
  if(!checking&&targetMode=="stark"){Enter54();return;}
  if (targetMode != "stark" && targetMode != "orb") return;
  displayMode = targetMode;
  Save();
  if (displayMode == "stark") {
   ShowStark(skipBoot: true);
  } else {
   if (starkWin != null && starkWin.IsVisible) { SetStarkRendering(false); starkWin.Hide(); }
   RestoreOrbOnly();
  }
  UpdateTray();
 }

 void RestoreOrbOnly() {
  if(!checking){TrayOnly632();return;}
  if (closing) return;
  EnsureOrbDecorated();
  StartOrbArt();
  manualPin = false; inTray = false; navHidden = false; navWasInTray = false;
  UpdateOverlay();
  if (!IsVisible) Show();
  WindowState = WindowState.Normal;
  if (!checking) { Activate(); if (pane == "") input.Focus(); }
  RefreshTimers(); UpdateTray();
  NotifyBridgeHudVis(true);
  if (ready && !checking) Post("music");
 }

 void ParkAllToTray() {
  if(!checking){TrayOnly632();return;}
  if (closing) return;
  if (!HasTray) {
   if (starkWin != null && starkWin.IsVisible) { starkWin.WindowState = WindowState.Minimized; SetStarkRendering(false); }
   else WindowState = WindowState.Minimized;
   NotifyBridgeHudVis(false);
   return;
  }
  if (starkPane != "") CloseStarkModal();
  if (pane != "") Dismiss();
  inTray = true;
  if (starkWin != null && starkWin.IsVisible) { SetStarkRendering(false); starkWin.Hide(); }
  if (IsVisible) Hide();
  UpdateOverlay(); UpdateTray();
  NotifyBridgeHudVis(bubble != null && bubble.IsVisible);
  if (!trayTipShown && !checking) {
   trayTipShown = true; Save();
   Balloon("Jarvis is in the system tray", "Click the tray icon to reopen Jarvis.");
  }
 }

 void HandleNavHide() {
  bool starkShown = starkWin != null && starkWin.IsVisible && starkWin.WindowState != WindowState.Minimized;
  bool mainShown = IsVisible && WindowState != WindowState.Minimized && pane == "";
  bool bubbleShown = bubble != null && bubble.IsVisible;
  if (!starkShown && !mainShown && !bubbleShown && !inTray) return;
  navPriorSurface = starkShown ? "stark" : bubbleShown ? "orb_mini" : mainShown ? "orb_main" : "tray";
  navHidden = true;
  navWasInTray = inTray || (!starkShown && !mainShown);
  if (starkShown) {
   SetStarkRendering(false);
   starkWin.Hide();
  }
  if (mainShown) {
   if (HasTray) { inTray = true; Hide(); }
   else { WindowState = WindowState.Minimized; }
  }
  UpdateOverlay(); UpdateTray(); RefreshTimers();
  NotifyBridgeHudVis(false);
 }

 void HandleNavShow() {
  if (!navHidden) return;
  navHidden = false;
  string prior = navPriorSurface;
  navPriorSurface = "";
  if (prior == "stark") {
   navWasInTray = false;
   ShowStark(skipBoot: true);
  } else if (prior == "orb_main" || (!navWasInTray && displayMode == "orb")) {
   navWasInTray = false;
   RestoreOrbOnly();
  } else {
   navWasInTray = false;
   inTray = true;
   UpdateOverlay(); UpdateTray(); RefreshTimers();
   NotifyBridgeHudVis(bubble != null && bubble.IsVisible);
  }
 }

 void UpdateStarkClock() {
  if (starkClock == null) return;
  var now = DateTime.Now;
  starkClock.Text = now.ToString("HH:mm:ss", CultureInfo.InvariantCulture);
  starkDate.Text = now.ToString("ddd dd MMM yyyy", CultureInfo.InvariantCulture).ToUpperInvariant();
  var ts = TimeSpan.FromSeconds(Math.Max(0, telUptimeS));
  starkUptime.Text = ((int)ts.TotalHours).ToString("00") + ":" + ts.Minutes.ToString("00") + ":" + ts.Seconds.ToString("00");
 }

 void StarkSyncAll() {
  if (starkWin == null) return;
  StarkSyncTopAndCore();
  StarkSyncChat();
  StarkSyncIntel();
  StarkSyncTelemetry();
  StarkSyncMedia();
 }

 void StarkSyncTopAndCore() {
  if (starkWin == null) return;
  bool online = ready && !failed && provider != "offline";
  starkSysOnline.Text = failed ? "FAULT DETECTED" : !ready ? "INITIALIZING" : online ? "SYSTEM ONLINE" : "LOCAL / OFFLINE";
  starkSysDot.Fill = ColorOf(failed ? "#FF5B4A" : !ready ? "#79CFFF" : online ? "#3FF5B8" : "#FFB84A");

  string pText = String.IsNullOrEmpty(provider) ? (failed ? "OFFLINE" : "CONNECTING") : provider.ToUpperInvariant();
  string mText = String.IsNullOrEmpty(model) ? "--" : model;
  starkProvModel.Text = pText + " // " + mText;
  starkAiDot.Fill = ColorOf((provider == "offline" || failed) ? "#FF7C5A" : "#4AEBC1");
  starkNet.Text = netOnline ? "ONLINE" : "DISCONNECTED";
  starkNet.Foreground = ColorOf(netOnline ? "#6AF4C8" : "#FF8866");
  starkLatency.Text = lastLatencyMs > 0 ? (lastLatencyMs + " ms") : "-- ms";

  bool liveMic = mic && voice == "ready";
  bool voiceBusyLoad = voice == "starting" || voice == "loading";
  bool voiceErr = !String.IsNullOrEmpty(voice) && (voice == "error" || voice.Contains("error"));
  starkMicDot.Fill = ColorOf(!mic ? "#FFB048" : liveMic ? "#3EF5B8" : voiceErr ? "#FF5B4A" : "#80C8FF");
  starkMicState.Text = !mic ? "MIC MUTED" : liveMic ? (wake ? "WAKE READY" : "MIC READY") : voiceErr ? "VOICE ERROR" : voiceBusyLoad ? "VOICE LOADING" : "TEXT INPUT";
  starkVoiceSub.Text = "VOICE LINK: " + (voice ?? "off").ToUpperInvariant() + (String.IsNullOrEmpty(stt) ? "" : " // " + stt.ToUpperInvariant());
  if (starkSessionText != null && starkSessionPill != null) {
   if (dndEnabled) {
    starkSessionText.Text = "DND ON";
    starkSessionText.Foreground = ColorOf("#FFD873");
    starkSessionPill.BorderBrush = ColorOf("#99FFB84A");
   } else if (convSessionActive) {
    starkSessionText.Text = convSessionTurns > 0 ? ("SESSION " + convSessionTurns) : "SESSION LIVE";
    starkSessionText.Foreground = ColorOf("#5CFFB8");
    starkSessionPill.BorderBrush = ColorOf("#993CF5A8");
   } else if (liveMic && wake) {
    starkSessionText.Text = "WAKE ARMED";
    starkSessionText.Foreground = ColorOf("#8EF4FF");
    starkSessionPill.BorderBrush = ColorOf("#6600DCFF");
   } else {
    starkSessionText.Text = "STANDBY";
    starkSessionText.Foreground = ColorOf("#7AB2CC");
    starkSessionPill.BorderBrush = ColorOf("#4400B4DF");
   }
  }
  starkBtnMicMute.Content = mic ? "MIC ON" : "MIC MUTED";
  starkBtnSpeak.Content = speak ? "VOICE OUT ON" : "VOICE OUT OFF";
  starkBtnStop.IsEnabled = ready;

  StarkSyncCoreBanner();
 }

 void StarkSyncCoreBanner() {
  if (starkWin == null) return;
  string vs = (interruptedReturnState != "" && DateTime.UtcNow < interruptedUntil) ? "interrupted" : state;
  string title = "STARK CORE // STANDBY";
  string detail = String.IsNullOrEmpty(message) ? "Awaiting voice wake word or command input" : Short(message);
  string col = "#8EF8FF";
  if (failed || !String.IsNullOrEmpty(hudErrorMsg)) {
   title = "STARK CORE // WARNING"; detail = !String.IsNullOrEmpty(hudErrorMsg) ? hudErrorMsg : error; col = "#FF9675";
  } else if (vs == "interrupted") {
   title = "STARK CORE // INTERRUPTED"; detail = "Speech or active execution halted — ready for new command"; col = "#FFE48A";
  } else if (vs == "listening") {
   title = "STARK CORE // LISTENING"; detail = String.IsNullOrEmpty(sttPartial) ? "Capturing microphone audio waveform..." : sttPartial; col = "#66FFE8";
  } else if (vs == "thinking") {
   title = "STARK CORE // PROCESSING"; detail = "Neural routing via " + (String.IsNullOrEmpty(provider) ? "AI engine" : provider.ToUpperInvariant()) + "..."; col = "#FFD873";
  } else if (vs == "speaking") {
   title = "STARK CORE // VOCALIZING"; detail = Short(message); col = "#96F8FF";
  } else if (vs == "executing") {
   title = "STARK CORE // EXECUTING ACTION"; detail = "Tool: " + activeTool + (String.IsNullOrEmpty(activeFgApp) ? "" : "  ->  " + activeFgApp); col = "#C4FFFF";
  }
  starkCoreTitle.Text = title;
  starkCoreTitle.Foreground = ColorOf(col);
  starkCoreDetail.Text = detail;
  starkSttBox.Visibility = (vs == "listening" && !String.IsNullOrEmpty(sttPartial)) ? Visibility.Visible : Visibility.Collapsed;
  starkSttText.Text = sttPartial;
 }

 void StarkSyncChat() {
  if (starkChatStack == null) return;
  starkChatStack.Children.Clear();
  if (history.Count == 0) {
   starkChatStack.Children.Add(new TextBlock {
    Text = "// No active transmissions in this session. Speak \"Hey Jarvis\" or enter a command below.",
    FontFamily = new FontFamily("Consolas"), FontSize = 11.5, Foreground = ColorOf("#5A90AC"), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(2, 6, 2, 6)
   });
   return;
  }
  int start = Math.Max(0, history.Count - 45);
  for (int i = start; i < history.Count; i++) {
   var item = history[i];
   string role = item[0], txt = item[1];
   bool isUser = role == "You", isAlert = role == "Alert";
   var box = new Border {
    Background = ColorOf(isUser ? "#2600A6D6" : isAlert ? "#30FF6238" : "#1D062038"),
    BorderBrush = ColorOf(isUser ? "#6600DCFF" : isAlert ? "#88FF7B4E" : "#3E00B8E6"),
    BorderThickness = new Thickness(isUser ? 0 : 2, 0.5, isUser ? 2 : 0, 0.5),
    Margin = new Thickness(isUser ? 28 : 0, 0, isUser ? 0 : 18, 7),
    Padding = new Thickness(10, 6, 10, 6),
    CornerRadius = new CornerRadius(2)
   };
   var sp = new StackPanel();
   sp.Children.Add(new TextBlock {
    Text = isUser ? "USER // DIRECTIVE" : isAlert ? "SYS // ALERT" : "J.A.R.V.I.S. // RESPONSE",
    FontFamily = new FontFamily("Consolas"), FontSize = 9.5, FontWeight = FontWeights.Bold,
    Foreground = ColorOf(isUser ? "#7CEFFF" : isAlert ? "#FFA885" : "#44E8FF")
   });
   sp.Children.Add(new TextBlock {
    Text = txt, FontFamily = new FontFamily("Segoe UI"), FontSize = 12.5, TextWrapping = TextWrapping.Wrap,
    Foreground = ColorOf(isAlert ? "#FFDCD0" : "#E8FAFF"), Margin = new Thickness(0, 2, 0, 0)
   });
   box.Child = sp;
   starkChatStack.Children.Add(box);
  }
  starkChatScroll.ScrollToEnd();
 }

 void StarkSyncIntel() {
  if (starkTask == null) return;
  starkTask.Text = activeTask;
  starkActiveApp.Text = String.IsNullOrEmpty(activeFgApp) ? "Desktop" : activeFgApp;
  starkActiveTool.Text = activeTool;
  bool running632=ready&&!failed&&operation541!="";
  starkExecProg.IsIndeterminate=running632;
  starkExecProg.Value=execProgress;
  starkExecBadge.Text=failed?"OFFLINE":!ready?"STARTING":running632?phase541.ToUpperInvariant():
   state=="speaking"?"SPEAKING":state=="listening"?"LISTENING":phase541!=""?phase541.ToUpperInvariant():
   state=="thinking"?"THINKING":state=="executing"?"EXECUTING":"NOMINAL";
  starkExecBadge.Foreground = ColorOf(failed || phase541=="Failed" || !String.IsNullOrEmpty(hudErrorMsg) ? "#FF9470" : state == "executing" ? "#FFD873" : "#56F2C2");
  starkErrorBox.Visibility = String.IsNullOrEmpty(hudErrorMsg) ? Visibility.Collapsed : Visibility.Visible;
  starkErrorText.Text = hudErrorMsg;

  starkActionFeed.Children.Clear();
  if (actionTrace.Count == 0) {
   starkActionFeed.Children.Add(new TextBlock {
    Text = "Awaiting tool execution trace...", FontFamily = new FontFamily("Consolas"), FontSize = 10, Foreground = ColorOf("#4D7E99")
   });
   return;
  }
  for (int i = actionTrace.Count - 1; i >= 0; i--) {
   var row = actionTrace[i];
   starkActionFeed.Children.Add(new TextBlock {
    Text = row[0] + "  " + row[1],
    FontFamily = new FontFamily("Consolas"), FontSize = 10, Foreground = ColorOf(i == actionTrace.Count - 1 ? "#BCEEFF" : "#6FA2BD"),
    TextTrimming = TextTrimming.CharacterEllipsis, Margin = new Thickness(0, 1, 0, 2)
   });
  }
 }

 void StarkSyncTelemetry() {
  if (starkTelCpu == null) return;
  starkTelCpuBar.Value = telCpu >= 0 ? Math.Min(100, telCpu) : 0;
  starkTelCpu.Text = telCpu >= 0 ? telCpu.ToString("0.0", CultureInfo.InvariantCulture) + " %" : "N/A";
  starkTelRamBar.Value = telRam >= 0 ? Math.Min(100, telRam) : 0;
  starkTelRam.Text = telRam >= 0 ? telRam.ToString("0", CultureInfo.InvariantCulture) + "% " + telRamUsed.ToString("0.0", CultureInfo.InvariantCulture) + "G" : "N/A";
  starkTelGpuBar.Value = telGpu >= 0 ? Math.Min(100, telGpu) : 0;
  starkTelGpu.Text = telGpu >= 0 ? telGpu.ToString("0.0", CultureInfo.InvariantCulture) + " %" : "N/A";
  double netScale = telNetKbps >= 0 ? Math.Min(100.0, Math.Log10(1.0 + telNetKbps) * 24.0) : 0;
  starkTelNetBar.Value = netScale;
  starkTelNet.Text = telNetKbps >= 0 ? telNetKbps.ToString("0.0", CultureInfo.InvariantCulture) + " KB/s" : "N/A";
  starkTelBatBar.Value = telBatPct >= 0 ? Math.Min(100, telBatPct) : 100;
  starkTelBat.Text = telBatPct >= 0 ? (telBatPlug ? "AC " : "DC ") + telBatPct + "%" : "AC PWR";

  if (sysVol >= 0) {
   suppressVolSlider = true;
   starkVolSlider.Value = sysVol;
   suppressVolSlider = false;
   starkVolText.Text = sysMuted ? "MUTE" : (sysVol + "%");
   starkBtnVolMute.Content = sysMuted ? "\uE74F" : "\uE767";
  }
 }

 static string FmtSec(int s) { if (s < 0) s = 0; return (s / 60) + ":" + (s % 60).ToString("00"); }

 void StarkSyncMedia() {
  if (starkMediaTitle == null) return;
  starkMediaApp.Text = String.IsNullOrEmpty(mediaAppName) ? "MEDIA" : mediaAppName.ToUpperInvariant();
  starkMediaTitle.Text = String.IsNullOrEmpty(track) ? "No active track" : track;
  starkMediaArtist.Text = String.IsNullOrEmpty(track) ? "Start Apple Music or ask Jarvis to play music" : (String.IsNullOrEmpty(artist) ? "Unknown artist" : artist);
  starkBtnPlayPause.Content = playing ? "\uE769" : "\uE768";
  starkBtnShuffle.Foreground = ColorOf(shuffle ? "#4CF4FF" : "#6F9AB3");
  starkMediaPos.Text = FmtSec(mediaPosS);
  starkMediaDur.Text = FmtSec(mediaDurS);
  starkMediaProg.Value = mediaDurS > 0 ? Math.Min(100.0, (mediaPosS * 100.0) / mediaDurS) : 0;
 }

 void SetMediaArtwork(string b64) {
  if (starkAlbumArt == null) return;
  string key = track + "|" + artist;
  if (String.IsNullOrEmpty(b64)) {
   starkAlbumArt.Source = null; starkAlbumArt.Visibility = Visibility.Collapsed; mediaArtCachedKey = ""; return;
  }
  if (key == mediaArtCachedKey && starkAlbumArt.Source != null) return;
  try {
   byte[] raw = Convert.FromBase64String(b64);
   var bmp = new BitmapImage();
   bmp.BeginInit(); bmp.StreamSource = new MemoryStream(raw); bmp.CacheOption = BitmapCacheOption.OnLoad; bmp.EndInit(); bmp.Freeze();
   starkAlbumArt.Source = bmp;
   starkAlbumArt.Visibility = Visibility.Visible;
   mediaArtCachedKey = key;
  } catch { starkAlbumArt.Visibility = Visibility.Collapsed; }
 }

 // ---- Modal & Stark Futuristic Settings Panel ----
 void OpenStarkModal(string name) {
  if (starkWin == null) return;
  starkPane = name;
  starkModalTitle.Text = name.ToUpperInvariant();
  starkModalStack.Children.Clear();
  starkModalActions.Children.Clear();
  starkModalShade.Visibility = Visibility.Visible;

  if (name == "Settings") BuildStarkSettingsPanel();
  else if (name == "Command Hub") BuildStarkHubPanel();
  else {
   // Reuse existing rich panels from JarvisOrb by rendering them inside starkModalStack
   OptionsBridgeTarget(name);
  }
  if (perfMode) SetStarkRendering(false);
 }

 void RequestHubData(string tab) {
  if (!ready || engine == null) return;
  try { Write(js.Serialize(new { kind = "hub_data", tab = tab ?? "api" })); } catch { }
 }

 void PostHubAction(string action, string arg, bool enabled = true, int minutes = 45) {
  if (!ready || engine == null) return;
  try { Write(js.Serialize(new { kind = "hub_action", action = action, arg = arg ?? "", enabled = enabled, minutes = minutes, tab = hubTab })); } catch { }
 }

 void HubLine(string left, string right, string color = "#C8F4FF") {
  var d = new DockPanel { Margin = new Thickness(2, 3, 2, 3) };
  var r = new TextBlock { Text = right ?? "", FontFamily = new FontFamily("Consolas"), FontSize = 11, Foreground = ColorOf(color), TextAlignment = TextAlignment.Right };
  DockPanel.SetDock(r, Dock.Right);
  d.Children.Add(r);
  d.Children.Add(new TextBlock { Text = left ?? "", FontFamily = new FontFamily("Consolas"), FontSize = 11, Foreground = ColorOf("#7AB6D0"), TextWrapping = TextWrapping.Wrap });
  starkModalStack.Children.Add(d);
 }

 void BuildStarkHubPanel() {
  if (starkModalStack == null || starkModalActions == null) return;
  starkPane = "Command Hub";
  starkModalTitle.Text = "STARK COMMAND HUB // v5.2.5";
  starkModalStack.Children.Clear();
  starkModalActions.Children.Clear();

  string[] tabKeys = new[] { "api", "study", "routines", "memory", "diagnostics" };
  string[] tabLabels = new[] { "API & QUOTA", "JEE STUDY", "ROUTINES", "MEMORY", "DIAGNOSTICS" };
  var bar = new Grid { Margin = new Thickness(0, 0, 0, 10) };
  for (int i = 0; i < tabKeys.Length; i++) {
   int idx = i;
   string tk = tabKeys[i];
   bar.ColumnDefinitions.Add(new ColumnDefinition());
   bool sel = (hubTab == tk);
   var b = new Button {
    Content = tabLabels[i], Margin = new Thickness(2, 0, 2, 0), Padding = new Thickness(6, 7, 6, 7),
    Background = ColorOf(sel ? "#7200D4FF" : "#220A2036"),
    Foreground = ColorOf(sel ? "#FFFFFF" : "#A2D8EC"),
    BorderBrush = ColorOf(sel ? "#CC6DF6FF" : "#44009CD4")
   };
   b.Click += (s, e) => { hubTab = tabKeys[idx]; RequestHubData(hubTab); BuildStarkHubPanel(); };
   Grid.SetColumn(b, i);
   bar.Children.Add(b);
  }
  starkModalStack.Children.Add(bar);

  if (lastHubData == null && lastApiUsage == null) {
   starkModalStack.Children.Add(new TextBlock {
    Text = "Querying live subsystem metrics from Mark II backend...",
    FontFamily = new FontFamily("Consolas"), FontSize = 11.5, Foreground = ColorOf("#8EDFF5"), Margin = new Thickness(4, 12, 4, 12)
   });
  } else if (hubTab == "api") {
   Dict api = (lastHubData != null && lastHubData.ContainsKey("api")) ? lastHubData["api"] as Dict : lastApiUsage;
   Dict today = api != null && api.ContainsKey("today") ? api["today"] as Dict : null;
   Dict led = api != null && api.ContainsKey("ledger") ? api["ledger"] as Dict : null;
   StarkSect("Daily API Consumption, Quotas & Scheduler");
   if (today == null && led == null) {
    HubLine("Status", "No API requests recorded yet", "#8CD6EE");
   } else {
    if (led != null) {
     Dict left = led.ContainsKey("left") ? led["left"] as Dict : null;
     HubLine("Scheduler Status", Val(led, "rate_status") + " (Queue " + Val(led, "queue_len") + ", Active " + Val(led, "active_concurrent") + "/" + Val(led, "max_concurrent") + ")", Num61(led, "recovery_s") > 0 ? "#FFD873" : "#5EFFBA");
     if (left != null) HubLine("Remaining Safe Budget (S / H / D)", Val(left, "session") + " / " + Val(left, "hour") + " / " + Val(left, "day"), "#AEE8FF");
     HubLine("60s Rate (RPM / TPM) & Cache/Dedup", Val(led, "rpm_current") + " RPM / " + Val(led, "tpm_current") + " TPM  ·  hits " + Val(led, "cache_hits") + "/" + Val(led, "dedup_hits"), "#8CD6EE");
    }
    if (today != null) {
     HubLine("Calls Today / Errors", Val(today, "calls") + " / " + Val(today, "errors"));
     HubLine("Measured Tokens (API metadata)", Val(today, "measured_tokens") + " (" + Val(today, "measured_calls") + " calls)", "#5EFFBA");
     HubLine("Fallback Estimated Tokens (approx)", Val(today, "estimated_tokens") + " (" + Val(today, "estimated_calls") + " calls)", "#FFD873");
     HubLine("Last Response Latency", (api != null ? Val(api, "last_latency_ms") : "--") + " ms");
    }
   }
   Dict models = led != null && led.ContainsKey("models") ? led["models"] as Dict : null;
   if (models != null && models.Count > 0) {
    StarkSect("Per-Model Tiers & Safety Circuits");
    foreach (var kv in models) {
     Dict md = kv.Value as Dict;
     if (md == null) continue;
     string circ = Val(md, "circuit"); if (circ == "") circ = "CLOSED";
     HubLine(kv.Key + " [T" + Val(md, "tier") + "]",
      "RPD " + Val(md, "used_today") + "/" + Val(md, "safe_rpd") + " | RPM " + Val(md, "rpm_60s") + "/" + Val(md, "safe_rpm") + " | " + circ,
      circ == "OPEN" ? "#FF9675" : "#5EFFBA");
    }
   }
   StarkSect("Provider Health");
   Dict provs = lastHubData != null && lastHubData.ContainsKey("providers") ? lastHubData["providers"] as Dict : null;
   if (provs != null) {
    foreach (var kv in provs) {
     Dict pd = kv.Value as Dict;
     if (pd == null) continue;
     bool ok = True(pd, "usable");
     string cd = Val(pd, "cooldown_s");
     string errTxt = Val(pd, "last_error");
     HubLine(kv.Key.ToUpperInvariant() + " // " + Val(pd, "model"),
      ok ? "USABLE" : ("COOLDOWN " + cd + "s " + errTxt), ok ? "#5EFFBA" : "#FF9675");
    }
   }
  } else if (hubTab == "study") {
   Dict st = lastHubData != null && lastHubData.ContainsKey("study") ? lastHubData["study"] as Dict : null;
   StarkSect("JEE Preparation Overview");
   if (st == null) {
    HubLine("Status", "Study data unavailable", "#FF9675");
   } else {
    HubLine("Studied Today / Daily Goal", Val(st, "today_minutes") + "m / " + Val(st, "daily_goal_minutes") + "m", "#6AF8C8");
    HubLine("Logged Mock Tests / Avg Accuracy", Val(st, "mocks_count") + " / " + Val(st, "avg_accuracy") + "%");
    Dict act = st.ContainsKey("active_timer") ? st["active_timer"] as Dict : null;
    if (act != null) HubLine("Active Study Timer", Val(act, "subject") + " - " + Val(act, "topic") + " (" + Val(st, "timer_remaining_seconds") + "s left)", "#FFD873");
    var wc = st.ContainsKey("weak_chapters") ? st["weak_chapters"] as System.Collections.IEnumerable : null;
    if (wc != null) {
     var wl = new List<string>();
     foreach (var x in wc) wl.Add(Convert.ToString(x));
     HubLine("Priority Weak Chapters", wl.Count > 0 ? String.Join(", ", wl.ToArray()) : "None flagged", wl.Count > 0 ? "#FFD873" : "#6AF8C8");
    }
   }
   var bPhy = new Button { Content = "+45m PHYSICS TIMER", Margin = new Thickness(3, 0, 3, 0) };
   bPhy.Click += (s, e) => PostHubAction("study_timer_start", "Physics", true, 45);
   var bStop = new Button { Content = "STOP TIMER", Margin = new Thickness(3, 0, 3, 0) };
   bStop.Click += (s, e) => PostHubAction("study_timer_stop", "");
   var bExp = new Button { Content = "EXPORT CSV", Margin = new Thickness(3, 0, 3, 0) };
   bExp.Click += (s, e) => PostHubAction("study_export", "csv");
   starkModalActions.Children.Add(bPhy);
   starkModalActions.Children.Add(bStop);
   starkModalActions.Children.Add(bExp);
  } else if (hubTab == "routines") {
   StarkSect("Saved Personal Routines");
   var list = lastHubData != null && lastHubData.ContainsKey("routines") ? lastHubData["routines"] as System.Collections.IEnumerable : null;
   if (list != null) {
    foreach (var obj in list) {
     Dict rt = obj as Dict;
     if (rt == null) continue;
     string rname = Val(rt, "name");
     bool ren = True(rt, "enabled");
     var row = new DockPanel { Margin = new Thickness(2, 4, 2, 4) };
     var runB = new Button { Content = "RUN", Padding = new Thickness(10, 4, 10, 4), Margin = new Thickness(4, 0, 0, 0) };
     runB.Click += (s, e) => PostHubAction("routine_run", rname);
     var togB = new Button { Content = ren ? "ON" : "OFF", Padding = new Thickness(8, 4, 8, 4), Margin = new Thickness(4, 0, 0, 0) };
     togB.Click += (s, e) => PostHubAction("routine_toggle", rname, !ren);
     DockPanel.SetDock(runB, Dock.Right);
     DockPanel.SetDock(togB, Dock.Right);
     row.Children.Add(runB);
     row.Children.Add(togB);
     row.Children.Add(new TextBlock { Text = rname.ToUpperInvariant() + " — " + Val(rt, "description"), FontFamily = new FontFamily("Consolas"), FontSize = 11, Foreground = ColorOf(ren ? "#C8F4FF" : "#6F889A"), TextWrapping = TextWrapping.Wrap, VerticalAlignment = VerticalAlignment.Center });
     starkModalStack.Children.Add(row);
    }
   }
  } else if (hubTab == "memory") {
   Dict mem = lastHubData != null && lastHubData.ContainsKey("memory") ? lastHubData["memory"] as Dict : null;
   StarkSect("Persistent Contextual Memory Controls");
   if (mem != null) {
    bool men = True(mem, "enabled");
    HubLine("Memory Persistence", men ? "ENABLED" : "DISABLED", men ? "#5EFFBA" : "#FF9675");
    HubLine("Stored Entries", "Facts: " + Val(mem, "facts_count") + " | Turns: " + Val(mem, "conversations_count") + " | Apps: " + Val(mem, "recent_apps_count") + " | Music: " + Val(mem, "music_history_count"));
    var facts = mem.ContainsKey("facts") ? mem["facts"] as System.Collections.IEnumerable : null;
    if (facts != null) {
     int shown = 0;
     foreach (var f in facts) {
      if (shown++ >= 8) break;
      starkModalStack.Children.Add(new TextBlock { Text = "  - " + Convert.ToString(f), FontFamily = new FontFamily("Consolas"), FontSize = 10.5, Foreground = ColorOf("#A0D8EE"), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 1, 0, 1) });
     }
    }
    var bTog = new Button { Content = men ? "DISABLE MEMORY" : "ENABLE MEMORY", Margin = new Thickness(3, 0, 3, 0) };
    bTog.Click += (s, e) => PostHubAction("memory_enable", "", !men);
    var bClrM = new Button { Content = "CLEAR MUSIC HIST", Margin = new Thickness(3, 0, 3, 0) };
    bClrM.Click += (s, e) => PostHubAction("memory_clear", "music");
    var bClrAll = new Button { Content = "CLEAR ALL MEMORY", Margin = new Thickness(3, 0, 3, 0), BorderBrush = ColorOf("#88FF6448") };
    bClrAll.Click += (s, e) => PostHubAction("memory_clear", "all");
    starkModalActions.Children.Add(bTog);
    starkModalActions.Children.Add(bClrM);
    starkModalActions.Children.Add(bClrAll);
   }
  } else {
   StarkSect("System Self-Diagnostics & Performance");
   Dict diag = lastHubData != null && lastHubData.ContainsKey("diagnostics") ? lastHubData["diagnostics"] as Dict : null;
   HubLine("Do Not Disturb (Proactive)", dndEnabled ? "ENABLED" : "OFF", dndEnabled ? "#FFD873" : "#6AF8C8");
   HubLine("Adaptive Render Mode", perfMode ? "PERFORMANCE (30 FPS max)" : "ADAPTIVE (15 / 33 / 60 FPS)");
   if (diag != null) {
    HubLine("Overall Health", True(diag, "healthy") ? "HEALTHY" : "ATTENTION NEEDED", True(diag, "healthy") ? "#5EFFBA" : "#FF9675");
    Dict aud = diag.ContainsKey("audio") ? diag["audio"] as Dict : null;
    if (aud != null) HubLine("Audio Mic / Speaker", (True(aud, "microphone_ok") ? "MIC OK" : "MIC ISSUE") + " // " + (True(aud, "speaker_ok") ? "SPEAKER OK" : "SPEAKER ISSUE"));
    var iss = diag.ContainsKey("issues") ? diag["issues"] as System.Collections.IEnumerable : null;
    if (iss != null) {
     foreach (var obj in iss) {
      Dict idict = obj as Dict;
      if (idict == null) continue;
      starkModalStack.Children.Add(new TextBlock {
       Text = "[" + Val(idict, "area").ToUpperInvariant() + "] " + Val(idict, "detail") + " -> " + Val(idict, "suggestion"),
       FontFamily = new FontFamily("Consolas"), FontSize = 10.5, Foreground = ColorOf("#FFD873"), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(2, 3, 2, 3)
      });
     }
    }
   }
   var bRec = new Button { Content = "RUN DIAGNOSTICS & RECOVER", Margin = new Thickness(3, 0, 3, 0) };
   bRec.Click += (s, e) => PostHubAction("diagnostics_recover", "");
   var bDnd = new Button { Content = dndEnabled ? "DISABLE DND" : "ENABLE DND", Margin = new Thickness(3, 0, 3, 0) };
   bDnd.Click += (s, e) => PostHubAction("dnd_toggle", "");
   starkModalActions.Children.Add(bRec);
   starkModalActions.Children.Add(bDnd);
  }
  var bRef = new Button { Content = "REFRESH", Margin = new Thickness(3, 0, 3, 0) };
  bRef.Click += (s, e) => RequestHubData(hubTab);
  starkModalActions.Children.Add(bRef);
 }

 void CloseStarkModal() {
  if (starkModalShade == null) return;
  starkPane = "";
  starkModalShade.Visibility = Visibility.Collapsed;
  starkModalStack.Children.Clear();
  starkModalActions.Children.Clear();
  if (starkWin.IsVisible && starkWin.WindowState != WindowState.Minimized) {
   SetStarkRendering(true);
   starkInput.Focus();
  }
 }

 void OptionsBridgeTarget(string name) {
  // Temporarily populate Orb Options panel cleanly and mirror or use Stark modal
  ShowPane(name);
  starkModalStack.Children.Add(new TextBlock {
   Text = "Opened in Orb drawer panel. Close drawer when finished, or return to Stark Settings.",
   FontFamily = new FontFamily("Consolas"), FontSize = 11.5, Foreground = ColorOf("#8EDFF5"), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 6, 0, 12)
  });
  var swBtn = new Button { Content = "OPEN SETTINGS IN STARK HUD" };
  swBtn.Click += (s, e) => { Dismiss(); OpenStarkModal("Settings"); };
  starkModalActions.Children.Add(swBtn);
  CloseStarkModal();
  RestoreOrbOnly();
  ShowPane(name);
 }

 void StarkSect(string title) {
  starkModalStack.Children.Add(new TextBlock {
   Text = "// " + title.ToUpperInvariant(), FontFamily = new FontFamily("Consolas"), FontSize = 11.5, FontWeight = FontWeights.Bold,
   Foreground = ColorOf("#58E4FF"), Margin = new Thickness(0, 12, 0, 6)
  });
 }

 void StarkRow(string[] labels, int sel, Action<int> pick) {
  var g = new Grid { Margin = new Thickness(0, 0, 0, 6) };
  for (int i = 0; i < labels.Length; i++) {
   int idx = i;
   g.ColumnDefinitions.Add(new ColumnDefinition());
   var b = new Button {
    Content = labels[i], Margin = new Thickness(3, 2, 3, 2), Padding = new Thickness(8, 7, 8, 7),
    Background = ColorOf(i == sel ? "#7200D4FF" : "#220A2036"),
    Foreground = ColorOf(i == sel ? "#FFFFFF" : "#A2D8EC"),
    BorderBrush = ColorOf(i == sel ? "#CC6DF6FF" : "#44009CD4")
   };
   b.Click += (s, e) => { pick(idx); Save(); ApplyStarkTheme(); OpenStarkModal("Settings"); };
   Grid.SetColumn(b, i);
   g.Children.Add(b);
  }
  starkModalStack.Children.Add(g);
 }

 void StarkToggle(string label, bool on, Action<bool> set) {
  var b = new Button {
   Content = (on ? "[ON]  " : "[OFF] ") + label, HorizontalContentAlignment = HorizontalAlignment.Left,
   Margin = new Thickness(2, 2, 2, 4), Padding = new Thickness(12, 8, 12, 8),
   Background = ColorOf(on ? "#3600C8FF" : "#1D08182C"),
   BorderBrush = ColorOf(on ? "#8800E5FF" : "#38007AA8")
  };
  b.Click += (s, e) => { set(!on); Save(); ApplyStarkTheme(); OpenStarkModal("Settings"); };
  starkModalStack.Children.Add(b);
 }

 void StarkSliderRow(string label, double val, double min, double max, Action<double> set) {
  var dock = new DockPanel { Margin = new Thickness(4, 4, 4, 6) };
  dock.Children.Add(new TextBlock {
   Text = label, Width = 175, FontFamily = new FontFamily("Consolas"), FontSize = 11, Foreground = ColorOf("#AEE8FF")
  });
  var read = new TextBlock {
   Text = (val * 100).ToString("0") + "%", Width = 46, TextAlignment = TextAlignment.Right,
   FontFamily = new FontFamily("Consolas"), FontSize = 11, Foreground = ColorOf("#5CE4FF")
  };
  DockPanel.SetDock(read, Dock.Right); dock.Children.Add(read);
  var sl = new Slider { Minimum = min, Maximum = max, Value = val, SmallChange = 0.05, LargeChange = 0.1 };
  sl.ValueChanged += (s, e) => {
   read.Text = (sl.Value * 100).ToString("0") + "%";
   set(sl.Value); Save(); ApplyStarkTheme();
  };
  dock.Children.Add(sl);
  starkModalStack.Children.Add(dock);
 }

 void BuildStarkSettingsPanel() {
  StarkSect("Display Mode & Visuals");
  StarkRow(new[] { "STARK FULLSCREEN", "ORB FLOATING", "BACKGROUND TRAY" }, displayMode == "orb" ? 1 : 0, i => {
   if (i == 0) SwitchDisplayMode("stark");
   else if (i == 1) { CloseStarkModal(); SwitchDisplayMode("orb"); }
   else { CloseStarkModal(); ParkAllToTray(); }
  });
  StarkRow(new[] { "STARK CYAN", "MARK GOLD", "ARCTIC WHITE", "STEALTH COBALT" },
   starkTheme == "mark_gold" ? 1 : starkTheme == "arctic_white" ? 2 : starkTheme == "stealth_cobalt" ? 3 : 0,
   i => starkTheme = i == 1 ? "mark_gold" : i == 2 ? "arctic_white" : i == 3 ? "stealth_cobalt" : "stark_cyan");
  StarkRow(new[] { "ANIM: HIGH", "ANIM: BALANCED", "ANIM: LOW" },
   animIntensity == "balanced" ? 1 : animIntensity == "low" ? 2 : 0,
   i => animIntensity = i == 1 ? "balanced" : i == 2 ? "low" : "high");

  StarkSliderRow("UI SCALE", hudScale, 0.85, 1.20, v => hudScale = v);
  StarkSliderRow("GLOW INTENSITY", glowIntensity, 0.30, 1.25, v => glowIntensity = v);
  StarkSliderRow("PANEL OPACITY", hudOpacity, 0.70, 1.00, v => hudOpacity = v);

  StarkToggle("Cinematic Startup Animation", startupAnim, b => startupAnim = b);
  StarkToggle("Performance Mode (Low GPU / 30 FPS)", perfMode, b => perfMode = b);
  StarkToggle("Reduce Motion (Accessibility)", quiet, b => quiet = b);
  StarkToggle("Close Button Hides to System Tray", closeToTray, b => closeToTray = b);

  StarkSect("Windows Startup Integration");
  int startup = -1; try { startup = LinkState(true, false); } catch { }
  StarkToggle("Launch on Windows Sign-In (Tray)", startup == 1, b => SetStartup(b));

  StarkSect("Audio Input (Microphone) & Speech Voice");
  if (micDevices.Count > 0) {
   var cmb = new ComboBox { Margin = new Thickness(2, 0, 2, 8), FontFamily = new FontFamily("Consolas"), FontSize = 11 };
   cmb.Items.Add("Windows Default Microphone");
   int pick = 0;
   for (int i = 0; i < micDevices.Count; i++) {
    cmb.Items.Add(micDevices[i]);
    if (!String.IsNullOrEmpty(currentMicDev) && micDevices[i].IndexOf(currentMicDev, StringComparison.OrdinalIgnoreCase) >= 0) pick = i + 1;
   }
   cmb.SelectedIndex = pick;
   cmb.SelectionChanged += (s, e) => {
    if (!ready) return;
    string chosen = cmb.SelectedIndex <= 0 ? "" : (string)cmb.SelectedItem;
    currentMicDev = chosen;
    try { Write(js.Serialize(new { kind = "prefs_backend", mic_device = chosen })); } catch { }
   };
   starkModalStack.Children.Add(cmb);
  }
  if (voiceCatalog.Count > 0) {
   var vcmb = new ComboBox { Margin = new Thickness(2, 0, 2, 8), FontFamily = new FontFamily("Consolas"), FontSize = 11 };
   int vpick = 0;
   for (int i = 0; i < voiceCatalog.Count; i++) {
    string vid = Val(voiceCatalog[i], "id"), vnm = Val(voiceCatalog[i], "name"), vds = Val(voiceCatalog[i], "desc");
    vcmb.Items.Add(vnm + " (" + vds + ")");
    if (vid == currentVoiceId) vpick = i;
   }
   vcmb.SelectedIndex = vpick;
   vcmb.SelectionChanged += (s, e) => {
    if (!ready || vcmb.SelectedIndex < 0) return;
    string vid = Val(voiceCatalog[vcmb.SelectedIndex], "id");
    currentVoiceId = vid;
    try { Write(js.Serialize(new { kind = "prefs_backend", tts_voice = vid })); } catch { }
   };
   starkModalStack.Children.Add(vcmb);
  }

  if (micDevices.Count == 0 && voiceCatalog.Count == 0) {
   starkModalStack.Children.Add(new TextBlock {
    Text = "Audio devices populate once voice subsystem initializes (or run without --muted).",
    FontFamily = new FontFamily("Consolas"), FontSize = 10.5, Foreground = ColorOf("#7BB2CC"), Margin = new Thickness(2, 0, 2, 6)
   });
  }
  StarkSect("AI Provider Priority (Keys Secured in Backend .env)");
  if (providerRows.Count > 0) {
   foreach (var pr in providerRows) {
    string nm = Val(pr, "name"), mod = Val(pr, "model");
    bool cfg = True(pr, "configured"), act = True(pr, "active");
    var rowBtn = new Button {
     Content = (act ? "[ACTIVE] " : cfg ? "[READY]  " : "[NO KEY] ") + nm.ToUpperInvariant() + (String.IsNullOrEmpty(mod) ? "" : "  //  " + mod),
     HorizontalContentAlignment = HorizontalAlignment.Left, Margin = new Thickness(2, 2, 2, 3),
     BorderBrush = ColorOf(act ? "#CC64F6FF" : "#36008CC2")
    };
    rowBtn.Click += (s, e) => {
     if (!ready) return;
     try { Write(js.Serialize(new { kind = "prefs_backend", provider_first = nm })); } catch { }
     Later(350, () => { if (starkPane == "Settings") OpenStarkModal("Settings"); });
    };
    starkModalStack.Children.Add(rowBtn);
   }
  } else {
   starkModalStack.Children.Add(new TextBlock {
    Text = "Primary provider: " + (String.IsNullOrEmpty(provider) ? "Mark II default" : provider + " (" + model + ")"),
    FontFamily = new FontFamily("Consolas"), FontSize = 11, Foreground = ColorOf("#A0D8EE")
   });
  }

  var btnDesk = new Button { Content = "CREATE DESKTOP SHORTCUT", Margin = new Thickness(4, 0, 4, 0) };
  btnDesk.Click += (s, e) => { DesktopLink(); CloseStarkModal(); };
  var btnRestart = new Button { Content = "RESTART BACKEND", Margin = new Thickness(4, 0, 4, 0) };
  btnRestart.Click += (s, e) => { CloseStarkModal(); Start(); };
  var btnQuit = new Button { Content = "EXIT JARVIS", Margin = new Thickness(4, 0, 4, 0), BorderBrush = ColorOf("#88FF6448"), Foreground = ColorOf("#FFB09C") };
  btnQuit.Click += (s, e) => Quit();
  starkModalActions.Children.Add(btnDesk);
  starkModalActions.Children.Add(btnRestart);
  starkModalActions.Children.Add(btnQuit);
 }
}

