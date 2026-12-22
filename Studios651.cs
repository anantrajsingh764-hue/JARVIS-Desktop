using System;
using System.IO;
using System.Linq;
using System.Collections;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using System.Windows.Threading;
using Dict=System.Collections.Generic.Dictionary<string,object>;
partial class JarvisOrb {
 Grid studios;
 Viewbox musicOrb651;
 StackPanel library651;
 TextBox filter651;
 string libraryKey="", repeat651="", lightFeedback="";
 Dict lamp651=new Dict();
 bool musicVisible;
 DateTime lastPoll651,lastMeter651;
 readonly DispatcherTimer studioTimer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(450)};
 readonly Dictionary<string,Window> floating=new Dictionary<string,Window>();
 readonly List<Action> studioUpdates=new List<Action>();
 readonly List<Action> musicUpdates=new List<Action>();
 static object[] Items651(object value){
  var seq=value as IEnumerable;
  return seq==null?new object[0]:seq.Cast<object>().ToArray();
 }
 static object[] Items651(Dict report,string key){return report.ContainsKey(key)?Items651(report[key]):new object[0];}
 static StackPanel Section651(Panel parent,string name,int column=0){
  var p=new StackPanel();
  Mount(parent,Frame54(p),column);
  if(name!="")Label54(p,name,22,White54).FontWeight=FontWeights.SemiBold;
  return p;
 }
 static void Limit651(TextBlock t,double height){t.MaxHeight=height;t.TextTrimming=TextTrimming.CharacterEllipsis;}
 void StudioWrite(string action,object value=null){
  if(checking||preview54)return;
  if(!ready){lightFeedback="Engine unavailable";return;}
  try{Write(js.Serialize(new{kind="studio651",action,value}));}
  catch{lightFeedback="Connection unavailable";}
 }
 void StudioInit(){
  studios=Mount(board,Matrix("*","*"),0,1);
  studios.Margin=Gap(24,12);
  studioTimer.Tick+=(s,e)=>StudioTick();
  BuildFloating("Music");BuildFloating("Lighting");
 }
 bool IsStudio(string name){
  return (full54&&!hidden54&&preset54==name&&centre!=null&&centre.IsVisible)||floating[name].IsVisible;
 }
 void StudioTick(){
  if(studios==null||closing)return;
  bool music=IsStudio("Music"),light=IsStudio("Lighting");
  if(music!=musicVisible&&ready){musicVisible=music;StudioWrite("visible",music);}
  if(music)foreach(var update in musicUpdates)update();
  if(light)foreach(var update in studioUpdates)update();
  if(!music&&!light){studioTimer.Stop();return;}
  if(DateTime.UtcNow>=lastPoll651){
   lastPoll651=DateTime.UtcNow.AddSeconds(2);
   if(music&&ready&&!checking&&!preview54)Post("music");
   if(light)StudioWrite("poll");
  }
 }
 void ShowStudio(string name){
  if(!full54||hidden54)Enter54();
  if(studios==null||hidden54)return;
  Layout54(name);
 }
 void SetStudio(string name){
  bool show=name=="Music"||name=="Lighting";
  body.Visibility=show?Visibility.Collapsed:Visibility.Visible;
  studios.Visibility=show?Visibility.Visible:Visibility.Collapsed;
  if(musicOrb651!=null){
   musicOrb651.Child=null;coreBox54.Child=core;musicOrb651=null;
  }
  if(!show)return;
  studios.Children.Clear();
  if(musicUpdates.Count>1)musicUpdates.RemoveRange(1,musicUpdates.Count-1);
  if(studioUpdates.Count>1)studioUpdates.RemoveRange(1,studioUpdates.Count-1);
  if(name=="Music")MusicPage();else LightingPage();
  if(!preview54&&!checking){studioTimer.Start();StudioTick();}
 }
 void BuildFloating(string name){
  bool music=name=="Music";
  var window=new Window{Title="JARVIS   /   "+name,Width=392,Height=music?575:695,MinWidth=360,MinHeight=320,
    Background=ColorOf("#080F21"),ShowInTaskbar=true,WindowStartupLocation=WindowStartupLocation.Manual};
  window.Resources.Add(typeof(Button),board.Resources[typeof(Button)]);
  floating[name]=window;
  var area=SystemParameters.WorkArea;
  window.Width=Math.Min(area.Width,Math.Max(360,Opt54(name+" width",window.Width)));
  window.Height=Math.Min(area.Height,Math.Max(320,Opt54(name+" height",window.Height)));
  window.Left=Math.Max(area.Left,Math.Min(area.Right-window.Width,Opt54(name+" left",area.Right-window.Width-24)));
  window.Top=Math.Max(area.Top,Math.Min(area.Bottom-window.Height,Opt54(name+" top",area.Top+40)));
  var pane=new StackPanel{Margin=Gap(12,10)};
  window.Content=Scroll54(pane);
  var row=Row54(pane);
  Btn54(row,"Open "+name+" Studio",()=>{window.Hide();ShowStudio(name);});
  window.Topmost=Opt54(name+" pinned",0)>0;
  Button pin=null;
  pin=Btn54(row,window.Topmost?"Unpin":"Pin",()=>{
   window.Topmost=!window.Topmost;pin.Content=window.Topmost?"Unpin":"Pin";
   opts[name+" pinned"]=window.Topmost?1:0;Save54();
  });
  if(music)Player651(pane,true);else LightEditor(pane,true);
  window.Closing+=(s,e)=>{
   if(closing||exiting)return;
   e.Cancel=true;window.Hide();
  };
  window.IsVisibleChanged+=(s,e)=>{
   if(window.IsVisible||closing||checking||preview54)return;
   var bounds=window.RestoreBounds;
   if(bounds.IsEmpty)return;
   opts[name+" left"]=bounds.Left;opts[name+" top"]=bounds.Top;
   opts[name+" width"]=bounds.Width;opts[name+" height"]=bounds.Height;Save54();
  };
 }
 void Float651(string name){
  if(studios==null){Enter54();Stop54();}
  if(studios==null)return;
  var window=floating[name];window.Show();window.WindowState=WindowState.Normal;window.Activate();
  if(name=="Lighting")StudioWrite("read");
  studioTimer.Start();StudioTick();
 }
 Polyline waveform651;
 Rectangle[] bars651;
 void Meter651(Dict d){
  if(preset54!="Music"||bars651==null)return;
  var bands=Items651(d,"bands");var wave=Items651(d,"wave");
  double gain=Opt54("Studio gain",1);
  if(bands.Length==32&&playing){
   for(int i=0;i<32;i++)latestAudioBands[i]=(float)Math.Min(1,Convert.ToDouble(bands[i])*gain);
   latestBandsAt=DateTime.UtcNow;hasLatestBands=true;
  }
  for(int i=0;i<bars651.Length;i++)bars651[i].Height=i<bands.Length?Math.Min(86,Convert.ToDouble(bands[i])*86*gain):0;
  var points=new PointCollection();
  for(int i=0;i<wave.Length;i++)points.Add(new Point(i*5,44-43*Math.Max(-1,Math.Min(1,Convert.ToDouble(wave[i])*gain))));
  waveform651.Points=points;lastMeter651=DateTime.UtcNow;
 }
 void MusicPage(){
  var layout=Mount(studios,Matrix("444 * 444","*"));
  var left=Section651(layout,"Library");
  coreBox54.Child=null;
  musicOrb651=Mount(left,new Viewbox{Child=core,Height=178});
  Btn54(left,"Open Apple Music",()=>open54.RaiseEvent(new RoutedEventArgs(Button.ClickEvent)));
  Btn54(left,"Favourite Songs",()=>MusicRequest("open favourite songs"));
  Btn54(left,"Recently Added",()=>MusicRequest("open recently added"));
  Btn54(left,"Shuffle DHH",()=>MusicRequest("shuffle my DHH playlist"));
  Label54(left,"PLAYLISTS",14,Ice);
  filter651=Field54(left,"Search discovered playlists");
  Btn54(left,"Find / refresh playlists",()=>MusicRequest("show my playlists"));
  library651=new StackPanel();var list=Scroll54(library651);list.Height=225;Mount(left,list);libraryKey="";
  var player=Section651(layout,"",1);
  Player651(player,false);
  var right=Section651(layout,"Audio spectrum",2);
  var plot=Mount(right,new Viewbox{Height=95,Margin=Gap(6,10)});
  var canvas=new Canvas{Width=480,Height=90};plot.Child=canvas;
  bars651=new Rectangle[32];
  for(int i=0;i<32;i++){
   var b=Mount(canvas,new Rectangle{Width=9,RadiusX=4,RadiusY=4,Height=0,Fill=PanelGlow("#99FAFF","#784DF1")});
   Canvas.SetBottom(b,0);Canvas.SetLeft(b,i*15);bars651[i]=b;
  }
  waveform651=Mount(canvas,new Polyline{Stroke=ColorOf("#FFF4FF"),StrokeThickness=1.6});
  var gain=Slider651(right,"Gain %",25,300,Opt54("Studio gain",1)*100);gain.ValueChanged+=(s,e)=>{opts["Studio gain"]=gain.Value/100;DelaySave54();};
  Label54(right,"MUSIC LIGHTING",15,Ice);
  AudioControls(right);
  Btn54(right,"Match album colour",AlbumLight);
  Btn54(right,"Floating mini-player",()=>Float651("Music"));
  Btn54(right,"Lighting Studio   ›",()=>Layout54("Lighting"));
  var feedback=Label54(right,"",15,Amber);Limit651(feedback,55);
  musicUpdates.Add(()=>{
   if((DateTime.UtcNow-lastMeter651).TotalSeconds>.5&&waveform651.Points.Count>0)Meter651(new Dict());
   feedback.Text=notice!=""?notice:lightFeedback;
   string key=filter651.Text+"|"+String.Join("|",playlistNames);
   if(key==libraryKey)return;
   libraryKey=key;library651.Children.Clear();
   foreach(var item in playlistNames.Where(x=>x.IndexOf(filter651.Text,StringComparison.OrdinalIgnoreCase)>=0)){
    string title=item;
    Label54(library651,title,17,White54);
    var row=Row54(library651);
    foreach(string mode in new[]{"play","shuffle"}){
     string action=mode;
     Btn54(row,action,()=>{
      if(!ready)return;
      PassFocus();
      try{Write(js.Serialize(new{kind="playlist",action,name=title}));}catch{Notify("Connection unavailable");}
     });
    }
   }
   if(library651.Children.Count==0)Label54(library651,playlistNames.Count==0?"Refresh to read your Apple Music playlists.":"No matches");
  });
  foreach(var update in musicUpdates)update();
 }
 void Player651(StackPanel p,bool mini){
  var art=Mount(p,new Grid{Height=mini?174:330,Margin=Gap(5,9)});
  var aura=Mount(art,new Border{CornerRadius=new CornerRadius(20),Background=PanelGlow("#313369","#142642")});
  var note=Label54(art,"♫",82,Ice);note.HorizontalAlignment=HorizontalAlignment.Center;
  var cover=Mount(art,new Image{Margin=Gap(8,8),Stretch=Stretch.Uniform});
  var title=Label54(p,"",mini?22:32,White54);Limit651(title,mini?34:48);
  var detail=Label54(p,"",17,Ice);Limit651(detail,45);
  var seek=Mount(p,new Slider{IsMoveToPointEnabled=true,ToolTip="Seek",Margin=Gap(6,6)});
  SeekBind54(seek,()=>Write(js.Serialize(new{kind="music",action="seek",pos_s=(int)seek.Value})));
  var clock=Label54(p,"",15);
  var row=Row54(p);row.HorizontalAlignment=HorizontalAlignment.Center;
  Btn54(row,"Previous",()=>Post("music","","previous"));
  var play=Btn54(row,"Play",()=>Post("music","","toggle"));HighlightControl(play,true);
  Btn54(row,"Next",()=>Post("music","","next"));
  var options=Row54(p);options.HorizontalAlignment=HorizontalAlignment.Center;
  var mix=Btn54(options,"Shuffle",()=>Post("music","","shuffle"));
  var repeat=Btn54(options,"Repeat",()=>Post("music","","repeat"));
  var volumeRow=Mount(p,Matrix("* 92","50"));
  var volume=Mount(volumeRow,new Slider{Maximum=100,VerticalAlignment=VerticalAlignment.Center,Margin=Gap(7,3),IsMoveToPointEnabled=true,ToolTip="System volume"});
  SeekBind54(volume,()=>Write(js.Serialize(new{kind="volume",action="set",value=(int)volume.Value})));
  var mute=Btn54(volumeRow,"Mute",()=>{try{Write(js.Serialize(new{kind="volume",action="mute",mute=!sysMuted}));}catch{Notify("Volume unavailable");}});
  Grid.SetColumn(mute,1);
  musicUpdates.Add(()=>{
   bool available=ready&&mediaAppName=="Apple Music"&&!String.IsNullOrWhiteSpace(track);
   var image=available?currentAlbumBitmap:null;
   if(cover.Source!=image){
    cover.Source=image;note.Visibility=image==null?Visibility.Visible:Visibility.Collapsed;
    aura.Background=image==null?(Brush)PanelGlow("#313369","#142642"):new RadialGradientBrush(artColor54,Color.FromRgb(16,22,46));
   }
   title.Text=available?track:"Apple Music";
   detail.Text=available?artist+(album54==""?"":"   /   "+album54):"Start a track in Apple Music";
   row.IsEnabled=mix.IsEnabled=available;
   play.Content=playing?"Pause":"Play";HighlightControl(mix,available&&shuffle);
   repeat.IsEnabled=available&&repeat651!="";
   repeat.Content=repeat.IsEnabled?"Repeat · "+repeat651:"Repeat unavailable";
   seek.IsEnabled=available&&mediaDurS>0;
   seek.Maximum=Math.Max(1,mediaDurS);
   if(!seek.IsMouseCaptureWithin)seek.Value=available?mediaPosS+(playing?Math.Min(5,Math.Max(0,(DateTime.UtcNow-artTime54).TotalSeconds)):0):0;
   clock.Text=available?FmtSec((int)seek.Value)+"   /   "+FmtSec(mediaDurS):"Playback unavailable";
   volumeRow.IsEnabled=ready&&sysVol>=0;
   if(!volume.IsMouseCaptureWithin)volume.Value=Math.Max(0,sysVol);
   mute.Content=sysMuted?"Unmute":"Mute";
  });
 }
 static Color Hue651(double hue,double saturation,double value){
  double h=(hue%360)/60,c=value*saturation,x=c*(1-Math.Abs(h%2-1)),m=value-c;
  double r=h<1||h>=5?c:h<2||h>=4?x:0;
  double g=h>=1&&h<3?c:h<1||h<4&&h>=3?x:0;
  double b=h>=3&&h<5?c:h>=2&&h<3||h>=5?x:0;
  return Color.FromRgb((byte)Math.Round(255*(r+m)),(byte)Math.Round(255*(g+m)),(byte)Math.Round(255*(b+m)));
 }
 static object[] Payload651(Color c){
  var rgb=System.Drawing.Color.FromArgb(c.R,c.G,c.B);
  int high=Math.Max(c.R,Math.Max(c.G,c.B)),low=Math.Min(c.R,Math.Min(c.G,c.B));
  if(high==0)return new object[]{"off"};
  return new object[]{"colour",(int)Math.Round(rgb.GetHue()),(int)Math.Round(1000.0*(high-low)/high),Math.Max(10,(int)Math.Round(high*1000.0/255))};
 }
 static Color Display651(object[] a){
  if(a.Length==4)return Hue651(Convert.ToDouble(a[1]),Convert.ToDouble(a[2])/1000,Convert.ToDouble(a[3])/1000);
  if(a.Length==3)return Hue651(34,.6*(1-Convert.ToDouble(a[2])/100),Convert.ToDouble(a[1])/100);
  return Colors.Black;
 }
 static BitmapSource wheel651;
 static BitmapSource Wheel651(){
  if(wheel651!=null)return wheel651;
  var bytes=new byte[256*256*4];
  for(int y=0;y<256;y++)for(int x=0;x<256;x++){
   double u=x-127.5,v=y-127.5,s=Math.Sqrt(u*u+v*v)/127.5;
   if(s>1)continue;
   var c=Hue651((Math.Atan2(v,u)*180/Math.PI+360)%360,s,1);
   int i=4*(y*256+x);bytes[i]=c.B;bytes[i+1]=c.G;bytes[i+2]=c.R;bytes[i+3]=255;
  }
  wheel651=BitmapSource.Create(256,256,96,96,PixelFormats.Bgra32,null,bytes,1024);
  wheel651.Freeze();return wheel651;
 }
 static Slider Slider651(Panel p,string name,double min,double max,double initial){
  var row=Mount(p,Matrix("122 * 51","34"));
  Label54(row,name,14);
  var slider=Mount(row,new Slider{Minimum=min,Maximum=max,Value=initial,IsSnapToTickEnabled=true,TickFrequency=1,IsMoveToPointEnabled=true,VerticalAlignment=VerticalAlignment.Center,ToolTip=name},1);
  var number=Label54(row,initial.ToString("0"),14,Ice);Grid.SetColumn(number,2);
  slider.ValueChanged+=(s,e)=>number.Text=slider.Value.ToString("0");
  return slider;
 }
 void AlbumLight(){
  if(currentAlbumBitmap==null||track==""||mediaAppName!="Apple Music"){lightFeedback="No Apple Music artwork available";return;}
  Color primary,secondary;
  AuroraOrbEngine.ExtractAlbumPalette(currentAlbumBitmap,out primary,out secondary);
  StudioWrite("set",Payload651(primary));
 }
 void AudioControls(StackPanel p){
  var mode=Mount(p,new ComboBox{ItemsSource=new[]{"Ambient","Bass","Spectrum","Beat","Cycle"},SelectedIndex=4,Margin=Gap(5,6),FontSize=17});
  var limit=Slider651(p,"Max brightness",1,100,Opt54("Music ceiling",72));
  var sensitivity=Slider651(p,"Sensitivity",1,100,Opt54("Music sensitivity",50));
  var smooth=Slider651(p,"Smoothing",1,100,Opt54("Music smoothing",60));
  mode.SelectedIndex=(int)Opt54("Music style",4);
  var row=Row54(p);
  Btn54(row,"Start sync",()=>{
   opts["Music style"]=mode.SelectedIndex;opts["Music ceiling"]=limit.Value;opts["Music sensitivity"]=sensitivity.Value;opts["Music smoothing"]=smooth.Value;Save54();
   StudioWrite("audio",new{mode=mode.SelectedItem.ToString(),limit=(int)limit.Value,sensitivity=(int)sensitivity.Value,smooth=(int)smooth.Value});
   StudioWrite("command","start laptop music sync");
  });
  Btn54(row,"Stop sync",()=>StudioWrite("command","stop laptop music sync"));
 }
 void LightingPage(){
  var layout=Mount(studios,Matrix("452 * 486","*"));
  LightEditor(Section651(layout,"Colour & white"),false);
  var middle=Section651(layout,"Wipro   /   DS22000",1);
  var tube=Mount(middle,new Border{Height=22,Margin=Gap(26,44),CornerRadius=new CornerRadius(11),Background=ColorOf("#344664")});
  var status=Label54(middle,"",16,Ice);Limit651(status,50);
  var feedback=Label54(middle,"",15,White54);Limit651(feedback,44);
  var row=Row54(middle);
  Btn54(row,"Refresh",()=>StudioWrite("read"));
  Btn54(row,"Restore",()=>StudioWrite("command","restore previous lighting"));
  Btn54(row,"Float controls",()=>Float651("Lighting"));
  Label54(middle,"Scenes",21,White54);
  var grid=Mount(middle,Matrix("* * *","47 47 47 47 47"));
  string[] names={"Study","Deep focus","Reading","Break","Relax","Sleep","Cinema","Morning","Sunset","Ocean","Forest","Cyberpunk","Neon purple","Golden hour","Midnight"};
  string[] colors={"DFFFFF","BAF8FF","FFF4DE","FFB260","FFD498","D88A43","E99553","FFE8BD","FF6239","0375F7","14975F","FF179D","9233FF","FFB728","192872"};
  object[][] whites={new object[]{"white",100,100},new object[]{"white",100,100},new object[]{"white",70,48},new object[]{"white",15,0},new object[]{"white",25,10}};
  for(int i=0;i<names.Length;i++){
   int index=i;string hex=colors[i];
   var button=Btn54(grid,names[i],()=>{
    if(index<5)StudioWrite("set",whites[index]);
    else if(index<8)StudioWrite("command",new[]{"sleep mode","cinema mode","good morning lighting"}[index-5]);
    else StudioWrite("set",Payload651((Color)ColorConverter.ConvertFromString("#"+hex)));
   });
   button.Background=PanelGlow("#67"+hex,"#152033");button.BorderBrush=ColorOf("#97"+hex);
   Grid.SetColumn(button,i%3);Grid.SetRow(button,i/3);
  }
  Label54(middle,"Last confirmed output",14);
  var last=Label54(middle,"",16,Ice);
  var effects=Row54(middle);
  Btn54(effects,"Anime Sync",()=>StudioWrite("command","start anime sync"));
  Btn54(effects,"Stop effects",()=>StudioWrite("command","stop light effects"));
  Btn54(effects,"Music Studio",()=>Layout54("Music"));
  studioUpdates.Add(()=>{
   var frame=Items651(lamp651,"confirmed");
   var color=Display651(frame);
   tube.Background=new SolidColorBrush(frame.Length==0?Color.FromRgb(48,64,81):color);
   tube.Effect=new System.Windows.Media.Effects.DropShadowEffect{BlurRadius=58,ShadowDepth=0,Opacity=.95,Color=color};
   status.Text=frame.Length==0?"Device state unavailable":frame[0]+"    "+Val(lamp651,"effect");
   last.Text=frame.Length==0?"—":String.Join("  ·  ",frame);
   feedback.Text=lightFeedback;
  });
  var scroll=Scroll54(new StackPanel());Mount(layout,scroll,2);
  var right=Section651((Panel)scroll.Content,"Anime Sync Pro");
  Calibration651(right);
  foreach(var update in studioUpdates)update();
  StudioWrite("read");
 }
 void LightEditor(StackPanel p,bool mini){
  var top=Row54(p);
  foreach(string action in new[]{"on","off"})Btn54(top,action.ToUpperInvariant(),()=>StudioWrite("command","turn "+action+" the light"));
  Btn54(top,"Anime Sync",()=>StudioWrite("command","start anime sync"));
  Btn54(top,"Stop",()=>StudioWrite("command","stop light effects"));
  var wheel=Mount(p,new Image{Source=Wheel651(),Width=mini?155:205,Height=mini?155:205,Margin=Gap(4,10),Cursor=System.Windows.Input.Cursors.Cross});
  var hue=Slider651(p,"Hue",0,359,205);
  var sat=Slider651(p,"Saturation",0,100,85);
  var level=Slider651(p,"Brightness",1,100,75);
  var temp=Slider651(p,"White · cool %",0,100,50);
  var fields=Mount(p,Matrix("* 81","52"));
  var hex=Field54(fields,"#RRGGBB or R,G,B");
  var swatch=Mount(fields,new Border{Margin=Gap(6,9),CornerRadius=new CornerRadius(7)},1);
  bool white=false,loading=false;
  Func<object[]> frame=()=>white?new object[]{"white",(int)level.Value,(int)temp.Value}:new object[]{"colour",(int)hue.Value,(int)sat.Value*10,(int)level.Value*10};
  Action preview=()=>{
   var c=Display651(frame());swatch.Background=new SolidColorBrush(c);
   hex.Text=c.ToString().Substring(3).Insert(0,"#");
  };
  Action<object[]> load=a=>{
   loading=true;white=a.Length==3;
   if(white){level.Value=Convert.ToDouble(a[1]);temp.Value=Convert.ToDouble(a[2]);}
   else if(a.Length==4){hue.Value=Convert.ToDouble(a[1]);sat.Value=Convert.ToDouble(a[2])/10;level.Value=Convert.ToDouble(a[3])/10;}
   loading=false;preview();
  };
  var debounce=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(180)};
  p.IsVisibleChanged+=(s,e)=>{if(!p.IsVisible)debounce.Stop();};
  debounce.Tick+=(s,e)=>{debounce.Stop();if(p.IsVisible)StudioWrite("set",frame());};
  foreach(var slider in new[]{hue,sat,level,temp}){
   slider.ValueChanged+=(s,e)=>{
    if(loading)return;
    if(s!=level)white=s==temp;
    preview();debounce.Stop();debounce.Start();
   };
   slider.PreviewMouseLeftButtonUp+=(s,e)=>{debounce.Stop();StudioWrite("set",frame());};
  }
  Action<Point> pick=point=>{
   double x=point.X-wheel.Width/2,y=point.Y-wheel.Height/2;
   hue.Value=(Math.Atan2(y,x)*180/Math.PI+360)%360;sat.Value=Math.Min(100,200*Math.Sqrt(x*x+y*y)/wheel.Width);
   white=false;preview();
  };
  wheel.MouseLeftButtonDown+=(s,e)=>{wheel.CaptureMouse();pick(e.GetPosition(wheel));};
  wheel.MouseMove+=(s,e)=>{if(wheel.IsMouseCaptured)pick(e.GetPosition(wheel));};
  wheel.MouseLeftButtonUp+=(s,e)=>{if(!wheel.IsMouseCaptured)return;pick(e.GetPosition(wheel));wheel.ReleaseMouseCapture();debounce.Stop();StudioWrite("set",frame());};
  preview();
  var row=Row54(p);
  Btn54(row,"Apply HEX / RGB",()=>{
   try{
    var parts=hex.Text.Trim().Split(',');
    var c=parts.Length==3?Color.FromRgb(byte.Parse(parts[0]),byte.Parse(parts[1]),byte.Parse(parts[2])):(Color)ColorConverter.ConvertFromString("#"+hex.Text.Trim().TrimStart('#'));
    var value=Payload651(c);load(value);StudioWrite("set",value);
   }catch{hex.Text="Use #RRGGBB or R,G,B";}
  });
  foreach(int cool in new[]{0,50,100}){
   var button=Btn54(row,cool==0?"Warm":cool==50?"Neutral":"Cool",()=>{
    white=true;temp.Value=cool;debounce.Stop();preview();StudioWrite("set",frame());
   });
   button.Padding=Gap(7,8);
  }
  Label54(p,"Saved scenes   /   select or name a colour",14);
  var select=Mount(p,new ComboBox{Margin=Gap(4,5),FontSize=16,Height=30});
  var name=Field54(p,"Scene name");
  string prior="";
  var actions=Row54(p);
  Btn54(actions,"Save",()=>StudioWrite("scene",new{name=name.Text,previous=prior,frame=frame()}));
  Btn54(actions,"New",()=>{prior="";name.Clear();select.SelectedIndex=-1;});
  Btn54(actions,"Delete",()=>{
   if(prior!=""&&MessageBox.Show("Delete "+prior+"?","Lighting",MessageBoxButton.YesNo)==MessageBoxResult.Yes)
    StudioWrite("scene",new{name=prior,previous=prior});
  });
  Btn54(actions,"Apply",()=>StudioWrite("set",frame()));
  select.SelectionChanged+=(s,e)=>{
   prior=select.SelectedItem as string??"";
   if(prior!=""){name.Text=prior;load(Items651(SubDict60(lamp651,"scenes"),prior));}
  };
  var hint=Label54(p,mini?"":"",14);
  var recents=Mount(p,new WrapPanel());
  string recentKey="";
  string key="";
  studioUpdates.Add(()=>{
   var scenes=SubDict60(lamp651,"scenes");string next=String.Join("|",scenes.Keys);
   if(next!=key){key=next;select.ItemsSource=scenes.Keys.ToList();}
   if(mini)hint.Text=lightFeedback;
   var recent=Items651(lamp651,"recent");string signature=js.Serialize(recent);
   if(signature!=recentKey){
    recentKey=signature;recents.Children.Clear();
    foreach(var item in recent){
     var color=Items651(item);
     var chip=Btn54(recents,"",()=>{load(color);StudioWrite("set",color);});
     chip.Width=37;chip.Height=25;chip.Background=new SolidColorBrush(Display651(color));chip.ToolTip="Use recent colour";
    }
   }
  });
  if(mini){
   var modes=Row54(p);
   Btn54(modes,"Music sync",()=>StudioWrite("command","start laptop music sync"));
   Btn54(modes,"Study",()=>StudioWrite("command","study lighting"));
   Btn54(modes,"Sleep",()=>StudioWrite("command","sleep mode"));
  }
 }
 void Calibration651(StackPanel p){
  var metrics=Label54(p,"",14,Ice);metrics.MinHeight=78;
  var zones=Mount(p,Matrix("* * * * *","32"));
  var chips=Enumerable.Range(0,5).Select(i=>Mount(zones,new Border{Margin=Gap(2,3),CornerRadius=new CornerRadius(5)},i)).ToArray();
  var profiles=Mount(p,new WrapPanel());
  var values=new Dictionary<string,Slider>();
  bool dirty=false;
  foreach(string profile in new[]{"True Colour","Smooth Anime","Cinematic","Gaming","Vibrant","Night","Ambient"}){
   Btn54(profiles,profile,()=>{dirty=false;StudioWrite("tune",profile);});
  }
  Label54(p,"Sampling accuracy",14);
  var detail=Mount(p,new ComboBox{ItemsSource=new[]{"high","balanced","fast"},SelectedIndex=0,Margin=Gap(5,6),ToolTip="Sampling accuracy"});
  Label54(p,"Black screen",14);
  var black=Mount(p,new ComboBox{ItemsSource=new[]{"off","dim"},SelectedIndex=0,Margin=Gap(5,6),ToolTip="Black screen behaviour"});
  var bars=Mount(p,new CheckBox{Content="Ignore black bars",Foreground=Brushes.White,Margin=Gap(6,6)});
  bool loading=false;
  detail.SelectionChanged+=(s,e)=>{if(!loading)dirty=true;};
  black.SelectionChanged+=(s,e)=>{if(!loading)dirty=true;};
  bars.Click+=(s,e)=>dirty=true;
  Action<string,string,int,int> add=(key,label,min,max)=>{
   var slider=Slider651(p,label,min,max,min);
   values[key]=slider;
   slider.ValueChanged+=(s,e)=>{if(!loading)dirty=true;};
  };
  add("brightness","Brightness",1,100);add("smoothing","Smoothing",0,90);add("saturation","Saturation",0,150);
  add("sensitivity","Scene cuts",0,100);add("flicker","Flash filter",0,100);add("fps","Capture FPS",2,30);
  add("night_limit","Night limit",1,100);add("minimum","Minimum",1,100);
  add("gamma","Gamma %",50,200);add("hue_shift","Hue offset",-30,30);
  foreach(var key in new[]{"red","green","blue"})add(key+"_gain",key+" gain",60,140);
  Label54(p,"Capture bounds   /   left, top, right, bottom %",14);
  var bounds=Field54(p,"Left, top, right, bottom in percent");
  bounds.TextChanged+=(s,e)=>{if(!loading)dirty=true;};
  var save=Btn54(p,"Save custom calibration",()=>{
   var config=new Dict();
   foreach(var entry in values)config[entry.Key]=(int)entry.Value.Value;
   config["accuracy"]=detail.SelectedItem;config["black"]=black.SelectedItem;
   config["letterbox"]=bars.IsChecked==true;
   try{config["region"]=bounds.Text.Split(',').Select(int.Parse).ToArray();}
   catch{lightFeedback="Use left, top, right, bottom percentages";return;}
   dirty=false;StudioWrite("tune",config);
  });
  var options=new Dictionary<string,Button>();
  Label54(p,"Automation",20,White54);
  var autoMusic=Btn54(p,"Sync when Apple Music plays",()=>StudioWrite("autoMusic",!True(lamp651,"autoMusic")));
  studioUpdates.Add(()=>HighlightControl(autoMusic,True(lamp651,"autoMusic")));
  foreach(string key in new[]{"adaptive study lighting","auto anime sync","auto cinema","gpu capture","sound reactive sync"}){
   string flag=key.Split(' ')[0];
   if(key=="auto anime sync")flag="auto_anime";
   if(flag=="sound")flag="beat";
   options[flag]=Btn54(p,key,()=>StudioWrite("command",(True(SubDict60(lamp651,"flags"),flag)?"disable ":"enable ")+key));
  }
  var row=Row54(p);var sunrise=Field54(row,"Daily sunrise HH:mm");sunrise.Text="06:30";sunrise.Width=85;
  Btn54(row,"Daily sunrise",()=>StudioWrite("command","set daily sunrise alarm for "+sunrise.Text));
  Btn54(row,"Cancel",()=>StudioWrite("command","cancel sunrise alarm"));
  var schedule=Row54(p);
  var at=Field54(schedule,"Time HH:mm");at.Text="18:30";at.Width=80;
  var scene=Mount(schedule,new ComboBox{Width=140,ItemsSource=new[]{"Sunset","Sleep","Reading","Relax","Study","Off"},SelectedIndex=0});
  Btn54(schedule,"Add daily",()=>StudioWrite("schedule",new{at=at.Text,scene=scene.SelectedItem}));
  var schedules=Mount(p,new StackPanel());
  string scheduleKey="";
  studioUpdates.Add(()=>{
   var rules=SubDict60(lamp651,"rules");
   var key=js.Serialize(rules);
   if(key==scheduleKey)return;
   scheduleKey=key;schedules.Children.Clear();
   foreach(var rule in rules){
    string stamp=rule.Key;
    Btn54(schedules,stamp+"   "+rule.Value+"    ·    Remove",()=>StudioWrite("schedule",new{at=stamp}));
   }
  });
  Btn54(p,"Study and break timers",()=>Layout54("Focus"));
  Btn54(p,"Music sync settings",()=>Layout54("Music"));
  studioUpdates.Add(()=>{
   var cfg=SubDict60(lamp651,"settings");
   
   save.IsEnabled=cfg.Count>0;
   if(!dirty&&cfg.Count>0){
    loading=true;
    foreach(var pair in values)if(cfg.ContainsKey(pair.Key))pair.Value.Value=Convert.ToDouble(cfg[pair.Key]);
    detail.SelectedItem=Val(cfg,"accuracy");black.SelectedItem=Val(cfg,"black");bars.IsChecked=True(cfg,"letterbox");
    bounds.Text=String.Join(",",Items651(cfg,"region"));loading=false;
   }
   foreach(var pair in options)HighlightControl(pair.Value,True(SubDict60(lamp651,"flags"),pair.Key));
   var samples=Items651(lamp651,"zones");
   for(int i=0;i<5;i++){
    var rgb=i<samples.Length?Items651(samples[i]):new object[0];
    chips[i].Background=rgb.Length==3?new SolidColorBrush(Color.FromRgb(Convert.ToByte(rgb[0]),Convert.ToByte(rgb[1]),Convert.ToByte(rgb[2]))):ColorOf("#253249");
   }
   metrics.Text=Val(lamp651,"status")==""?"Start Anime Sync to view live sampling.\nFive screen zones  ·  One batten colour":
     Val(lamp651,"status")+"   •   "+Val(lamp651,"capture")+" fps   /   "+Val(lamp651,"writes")+" writes/s\n"+
     "RGB "+String.Join(" ",Items651(lamp651,"rgb"))+"   •   "+Val(lamp651,"latency")+" ms   •   "+Val(lamp651,"retries")+" retries\n"+
     "Sent "+String.Join(" ",Items651(lamp651,"requested"))+"   •   "+Val(lamp651,"skipped")+" skipped";
  });
 }
 bool StudioEvent(string kind,Dict data){
  if(kind=="studio651"){

   if(Val(data,"message")!="")lightFeedback=Val(data,"message");
   if(data.ContainsKey("settings"))lamp651=data;
   else if(Val(data,"message")!="")lamp651.Remove("confirmed");
   return true;
  }
  if(kind=="spectrum651"){Meter651(data);return true;}
  if(kind=="music")repeat651=Val(data,"repeat");
  if(kind=="ready"){musicVisible=false;if(studios!=null)studioTimer.Start();}
  if(kind!="mode54")return false;
  string target=Val(data,"target");
  if(!new[]{"Music","Lighting","MiniMusic","MiniLight","AlbumLight","FavouriteLight"}.Contains(target))return false;
  bool ok=false;
  try{
   if(target=="AlbumLight"&&currentAlbumBitmap!=null&&mediaAppName=="Apple Music"&&track!=""){AlbumLight();ok=true;}
   else if(target=="FavouriteLight"){StudioWrite("command","save scene favourite");ok=true;}
   else if(target=="Music"||target=="Lighting"){ShowStudio(target);ok=centre.IsVisible&&preset54==target;}
   else if(target=="MiniLight"||target=="MiniMusic"){
    string name=target=="MiniLight"?"Lighting":"Music";Float651(name);ok=floating[name].IsVisible;
   }
  }finally{Write(js.Serialize(new{kind="ui_result61",token=Val(data,"token"),result=ok?target:"unavailable"}));}
  return true;
 }
}

