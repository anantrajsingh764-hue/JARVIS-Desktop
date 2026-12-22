using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Automation;
using System.Windows.Threading;
using System.Globalization;
using Dict=System.Collections.Generic.Dictionary<string,object>;

[assembly:System.Reflection.AssemblyTitle("Jarvis 6.5.1 FUSION")]
[assembly:System.Reflection.AssemblyProduct("Jarvis 6.5.1 FUSION")]
[assembly:System.Reflection.AssemblyDescription("JARVIS 6.5.1 FUSION Music and Lighting Studio")]
[assembly:System.Reflection.AssemblyVersion("6.5.1.0")]
[assembly:System.Reflection.AssemblyFileVersion("6.5.1.0")]
partial class JarvisOrb {
 readonly DispatcherTimer clockTick=new DispatcherTimer();
 readonly ScaleTransform skyPulse=new ScaleTransform(1,1);
 static Pen Stroke(string color,double width){
    var p=new Pen(ColorOf(color),width){StartLineCap=PenLineCap.Round,EndLineCap=PenLineCap.Round};
    p.Freeze();return p;
 }
 static double S(double v){return Math.Sin(v);}
 static double C(double v){return Math.Cos(v);}
 static Point Polar(double r,double t){return new Point(183+r*C(t),183+r*S(t));}
 void Atmosphere(){
    var sky=Get<Image>("Sky");sky.RenderTransform=skyPulse;
    var visual=new DrawingVisual();var rnd=new Random(791);
    using(var d=visual.RenderOpen()){
      for(int side=-1;side<=1;side+=2){
        var line=new LinearGradientBrush{StartPoint=new Point(419,0),EndPoint=new Point(419+side*419,0),MappingMode=BrushMappingMode.Absolute};
        string[] palette=side<0?new[]{"#00217DF9","#8B2EB3FF","#F04BE7FA","#70408BDF","#00173884"}:new[]{"#003B80FA","#897591FF","#F49292FF","#716D67EB","#002E5687"};
        int h=0;foreach(double z in new[]{0,.28,.56,.82,1})line.GradientStops.Add(new GradientStop(ColorOf(palette[h++]).Color,z));line.Freeze();
        for(int j=0;j<76;j++){
          double k=(j-37.5)/37.5;
          var path=new StreamGeometry();
          using(var f=path.Open()){
            for(int a=0;a<=155;a++){
              double q=a/155.0,u=q*310+108,x=419+side*u;
              double y=184+side*(23*S(q*6.8+1.18+k*.92)+10*S(q*12.4-2.19+k*.5))+k*(28+15*C(q*8.1+1.8))+8*S(q*11+2*k+side);
              y+=side*12*S(q*4+1.5);
              var pt=new Point(x,y);
              if(a==0)f.BeginFigure(pt,false,false);else f.LineTo(pt,true,false);
            }
          }
          path.Freeze();
          d.PushOpacity(.085+.21*Math.Pow(Math.Abs(C(k*4)),14)+(j%13==0?.11:0));
          d.DrawGeometry(null,new Pen(line,.58),path);
          d.Pop();
        }
      }
      for(int i=0;i<1160;i++){
        double x=rnd.NextDouble()*836+1,y=24+rnd.NextDouble()*329,dx=x-419,dy=y-184;
        double r=Math.Sqrt(dx*dx+dy*dy);if(r<130)continue;
        double w=rnd.NextDouble(),v=Math.Pow(w,6);
        var b=ColorOf(i%4==0?"#ADF9FF":x<419?"#52CFFF":"#8A9FFF");
        d.PushOpacity((.09+.62*v)*Math.Exp(-Math.Abs(dy)*.008)*Math.Min(1,(420-Math.Abs(dx))/90));
        d.DrawEllipse(b,null,new Point(x,y),.42+v*.85,.42+v*.85);
        if(v>.93){d.PushOpacity(.15);d.DrawEllipse(b,null,new Point(x,y),3,3);d.Pop();}
        d.Pop();
      }
    }
    var bmp=new RenderTargetBitmap(1676,756,192,192,PixelFormats.Pbgra32);bmp.Render(visual);bmp.Freeze();sky.Source=bmp;
    var ticks=Get<System.Windows.Controls.Canvas>("Ticks");
    var dial=new DrawingVisual();
    using(var d=dial.RenderOpen()){
      foreach(int r in new[]{142,154,171})d.DrawEllipse(null,Stroke(r==154?"#40589BC1":"#294893D9",.85),new Point(183,183),r,r);
      for(int i=0;i<180;i++){
         double t=i*Math.PI/90;
         d.DrawLine(Stroke(i%15==0?"#AA8ADCFB":i%5==0?"#6359B9F2":"#404C91D5",i%15==0?1.4:.85),Polar(i%15==0?160:i%5==0?163:166,t),Polar(169,t));
         if(i%45==0){
           d.DrawEllipse(ColorOf("#283BDFFC"),null,Polar(154,t),6,6);
           d.DrawEllipse(ColorOf("#A6F6FF"),null,Polar(154,t),2.5,2.5);
         }
      }
      for(int i=0;i<8;i++){
        double start=Math.PI/4*i+.27;
        var path=new StreamGeometry();
        using(var f=path.Open()){
          f.BeginFigure(Polar(154,start),false,false);
          f.ArcTo(Polar(154,start+.24),new Size(154,154),0,false,SweepDirection.Clockwise,true,false);
        }
        d.DrawGeometry(null,Stroke(i%2==0?"#947292FF":"#AF48CDF8",1.7),path);
      }
    }
    var g=new RenderTargetBitmap(732,732,192,192,PixelFormats.Pbgra32);g.Render(dial);g.Freeze();
    ticks.Children.Add(new Image{Width=366,Height=366,Source=g});
 }
 bool focusPending;
 double FocusLeft(){
   double now=(DateTime.UtcNow-new DateTime(1970,1,1,0,0,0,DateTimeKind.Utc)).TotalSeconds;
   double due=Double.MaxValue;
   foreach(var row in alarmRows){
      double n;
      if(Val(row,"kind")=="timer"&&Val(row,"label")=="Focus"&&Double.TryParse(Val(row,"stamp"),NumberStyles.Float,CultureInfo.InvariantCulture,out n)&&n>now&&n<due)due=n;
   }
   return due==Double.MaxValue?0:Math.Ceiling(due-now);
 }
 void RefreshFocus(){
    double secs=FocusLeft();bool active=secs>0;
    L("TimerText").Text=active?"Focus  "+((int)secs/60).ToString("00")+":"+((int)secs%60).ToString("00"):focusPending?"Starting…":"Focus 25 min";
    B("FocusTimer").ToolTip=active?"Manage your running laptop timer":"Start a 25-minute laptop timer";
    B("FocusTimer").IsEnabled=ready&&!focusPending;
    if(ready&&active&&IsVisible&&WindowState!=WindowState.Minimized&&!closing)clockTick.Start();else clockTick.Stop();
 }
 void FocusSession(){
    if(!ready||focusPending)return;
    if(FocusLeft()>0){ShowPane(AlarmTitle);return;}
    focusPending=true;RefreshFocus();SendSchedule("timer",25);
    Later(7000,()=>{if(focusPending){focusPending=false;RefreshFocus();SendSchedule("list");Notify("Check Alarms and timers to confirm your timer.");}});
 }
 void Shortcuts(){
    clockTick.Interval=TimeSpan.FromSeconds(1);clockTick.Tick+=(s,e)=>RefreshFocus();
    On("Dhh",()=>MusicRequest("shuffle my DHH playlist"));
    On("FocusTimer",FocusSession);
    On("More",()=>ShowPane("Actions"));
    On("NewChat",NewConversation);
    On("PlayPause",()=>Post("music","","toggle"));
    AutomationProperties.SetName(input,"Message Jarvis");
    foreach(string n in new[]{"Talk","Stop","More","Dhh","NewChat","History","Settings","Send","Minimize","Galaxy","Close","Alarms","Float","FocusTimer","PlayPause","Music","Mic","Speak","Back"})
        AutomationProperties.SetName(B(n),Convert.ToString(B(n).ToolTip));
    PreviewKeyDown+=(s,e)=>{
      if(Keyboard.Modifiers!=ModifierKeys.Control)return;
      if(e.Key==Key.K){if(pane=="Actions")Dismiss();else if(pane=="")ShowPane("Actions");e.Handled=true;}
      if(e.Key==Key.L&&pane==""){input.Focus();input.SelectAll();e.Handled=true;}
      if(e.Key==Key.N&&ready&&(pane==""||pane=="Conversation")){NewConversation();e.Handled=true;}
    };
    var field=Get<Border>("Composer");
    var normal=field.BorderBrush;
    input.GotKeyboardFocus+=(s,e)=>field.BorderBrush=new LinearGradientBrush(ColorOf("#64DDF9").Color,ColorOf("#697BF0").Color,12);
    input.LostKeyboardFocus+=(s,e)=>field.BorderBrush=normal;
 }
 void NewConversation(){
   if(!ready)return;
   if(history.Count==0&&input.Text.Length==0){Post("clear");input.Focus();return;}
   ShowPane("New conversation");
 }
 void RefreshQuick(){
    B("Dhh").IsEnabled=ready;
    B("NewChat").IsEnabled=ready;
    B("PlayPause").Visibility=track!=""&&ready?Visibility.Visible:Visibility.Collapsed;
    B("PlayPause").Content=playing?"\uE769":"\uE768";
    B("PlayPause").ToolTip=playing?"Pause Apple Music":"Resume Apple Music";
    RefreshFocus();
 }
 TextBox searchAction;
 void CommandMenu(){
   var box=new TextBox{FontSize=16,Padding=new Thickness(13,9,12,9),Background=ColorOf("#10283B"),Foreground=Brushes.White,BorderBrush=ColorOf("#457592"),CaretBrush=Brushes.White,MaxLength=80,Margin=new Thickness(2,2,9,10)};
   searchAction=box;
   AutomationProperties.SetName(box,"Filter actions");
   var list=new StackPanel();var commands=new List<string[]>();var run=new List<Action>();
   Action<string,string,string,Action> add=(glyph,name,help,action)=>{commands.Add(new[]{glyph,name,help});run.Add(action);};
   add("\uE81C","Conversation","Ctrl + H",()=>ShowPane("Conversation"));
   if(ready){
     add("\uE916",FocusLeft()>0?"View focus timer":"Start a 25-minute focus timer","Laptop",FocusSession);
     add("\uE8B1","Shuffle DHH","Apple Music",()=>MusicRequest("shuffle my DHH playlist"));
     add("\uE8D6","Apple Music","Playback and library",()=>{ShowPane("Apple Music");Post("music");});
     add("\uE8FD","Find my playlists","Scan Apple Music",()=>MusicRequest("show my playlists"));
     add("\uE710","New conversation","Ctrl + N",NewConversation);
   }

   add("\uE823","Alarms and timers","Laptop",()=>ShowPane(AlarmTitle));
   add("\uE70A","Galaxy Tab S10 Lite","Tablet controls",()=>ShowPane(MobileTitle));
   add("\uE713","Settings","Startup and appearance",()=>ShowPane("Settings"));
   add("\uE774","OmniGPT","Connection and test chat",()=>ShowPane("OmniGPT"));
   add("\uE950","Engine","Mark II and desktop shortcut",()=>ShowPane("Engine"));
   add("\uEE49","Floating orb","Minimize to overlay",Float);
   add("\uE73F","Hide in tray","Background mode",Park);
   var matches=new List<int>();var rows=new List<Button>();int chosen=0;
   Action<int> choose=i=>{
     if(rows.Count==0)return;
     chosen=(i+rows.Count)%rows.Count;
     for(int b=0;b<rows.Count;b++)rows[b].Background=ColorOf(b==chosen?"#1D4058":"#102237");
     rows[chosen].BringIntoView();
   };
   Action<int> execute=i=>{if(i<0||i>=matches.Count)return;var a=run[matches[i]];Dismiss();a();};
   Action filter=()=>{
      matches.Clear();rows.Clear();list.Children.Clear();
      for(int i=0;i<commands.Count;i++){
        var opt=commands[i];if((opt[1]+" "+opt[2]).IndexOf(box.Text.Trim(),StringComparison.OrdinalIgnoreCase)<0)continue;
        int slot=matches.Count;matches.Add(i);
        var grid=new DockPanel{Width=457};
        var sym=PrefText(opt[0],16,"#71E9F8");sym.Width=33;sym.FontFamily=new FontFamily("Segoe MDL2 Assets");grid.Children.Add(sym);
        var help=PrefText(opt[2],12.5,"#9FB8CF");DockPanel.SetDock(help,Dock.Right);grid.Children.Add(help);
        grid.Children.Add(PrefText(opt[1],14,"#EDF7FF",true));
        var b=new Button{Content=grid,Margin=new Thickness(1,2,6,2),Padding=new Thickness(11,9,11,9)};
        AutomationProperties.SetName(b,opt[1]);b.Click+=(s,e)=>execute(slot);list.Children.Add(b);rows.Add(b);
      }
      if(matches.Count==0)list.Children.Add(PrefText("No matching actions. Try music, timer or tablet.",14,"#B3CAEA"));
      choose(0);
   };
   box.TextChanged+=(s,e)=>filter();
   box.PreviewKeyDown+=(s,e)=>{
     if(e.Key==Key.Down||e.Key==Key.Up){choose(chosen+(e.Key==Key.Down?1:-1));e.Handled=true;}
     else if(e.Key==Key.Enter){execute(chosen);e.Handled=true;}
   };
   var holder=new Grid{Margin=new Thickness(2,2,6,10)};
   var placeholder=PrefText("Search actions…",15,"#899FB9");placeholder.IsHitTestVisible=false;placeholder.Margin=new Thickness(44,0,0,0);
   var glass=PrefText("\uE721",15,"#80D9F8");glass.FontFamily=new FontFamily("Segoe MDL2 Assets");glass.IsHitTestVisible=false;glass.Margin=new Thickness(14,0,0,0);
   box.Background=Brushes.Transparent;box.BorderThickness=new Thickness(0);box.Padding=new Thickness(42,10,8,10);box.Margin=new Thickness(0);
   holder.Children.Add(new Border{Background=ColorOf("#10273B"),BorderBrush=ColorOf("#447494"),BorderThickness=new Thickness(1),CornerRadius=new CornerRadius(13)});
   holder.Children.Add(box);holder.Children.Add(placeholder);holder.Children.Add(glass);
   box.TextChanged+=(s,e)=>placeholder.Visibility=box.Text.Length==0?Visibility.Visible:Visibility.Hidden;
   Options.Children.Add(holder);
   Options.Children.Add(new ScrollViewer{Content=list,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,Height=330});
   Caption("Type to filter   ·   ↑ ↓ to select   ·   Enter to run   ·   Esc to close");
   filter();box.Focus();
 }
 void ChatRow(string who,string body){
   bool mine=who=="You";
   var box=new StackPanel();
   var bar=new DockPanel();
   var copy=new Button{Content="\uE8C8",FontFamily=new FontFamily("Segoe MDL2 Assets"),FontSize=13,ToolTip="Copy message",MinHeight=24,MinWidth=26,Padding=new Thickness(6,3,6,3)};
   AutomationProperties.SetName(copy,"Copy "+who+" message");
   copy.Click+=(s,e)=>{try{Clipboard.SetText(body);copy.Content="\uE73E";}catch{copy.ToolTip="Clipboard busy. Try again.";}Later(1550,()=>copy.Content="\uE8C8");};
   DockPanel.SetDock(copy,Dock.Right);bar.Children.Add(copy);
   if(mine){
     var reuse=new Button{Content="Edit",ToolTip="Put this command in the input box",FontSize=12.5,MinHeight=24,Padding=new Thickness(7,2,7,2)};
     reuse.Click+=(s,e)=>{Dismiss();input.Text=body;input.CaretIndex=input.Text.Length;input.Focus();};DockPanel.SetDock(reuse,Dock.Right);bar.Children.Add(reuse);
   }
   bar.Children.Add(PrefText(who,13,mine?"#BDC3FF":"#71E6F6",true));
   box.Children.Add(bar);
   box.Children.Add(new TextBox{Text=body,IsReadOnly=true,TextWrapping=TextWrapping.Wrap,FontSize=14.5,Foreground=ColorOf("#E5F3FF"),BorderThickness=new Thickness(0),Padding=new Thickness(0,3,0,2),Background=Brushes.Transparent});
   Options.Children.Add(new Border{Child=box,CornerRadius=new CornerRadius(14),Background=ColorOf(mine?"#1D2846":"#10283D"),Margin=new Thickness(mine?50:1,2,mine?10:55,9),Padding=new Thickness(15,8,13,12)});
 }
}


