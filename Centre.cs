using System;
using System.Linq;
using System.IO;
using System.Diagnostics;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Threading;
using System.Windows.Interop;
using System.Windows.Shapes;
using Forms=System.Windows.Forms;
using Dict=System.Collections.Generic.Dictionary<string,object>;
partial class JarvisOrb {
 Window centre;
 Grid board,body;
 Reactor core;
 StackPanel leftRail,rightRail,exchange;
 Border sheet;
 TextBlock link54,time54,state54,job54,song54,progress54,focus54,stats54,headline54;
 TextBox dialog54,query54,chapter54;
 Image cover54;
 Button play54,mute54,talk54;
 Slider seek54,vol54;
 ProgressBar work54,goal54;
 Dictionary<string,Border> cards=new Dictionary<string,Border>();
 Dictionary<string,double> opts=new Dictionary<string,double>();
 readonly Dictionary<string,Button> dashboardModes=new Dictionary<string,Button>();
 Border roomControls;
 static void HighlightControl(Button button,bool selected){
  button.Background=ColorOf(selected?"#70EEFF":"#171D3455");
  button.BorderBrush=ColorOf(selected?"#A3FAFF":"#415D8CAD");
  button.Foreground=ColorOf(selected?"#031724":"#DAECFF");
  button.FontWeight=selected?FontWeights.SemiBold:FontWeights.Normal;
 }
 static LinearGradientBrush PanelGlow(string start,string end){
  var brush=new LinearGradientBrush((Color)ColorConverter.ConvertFromString(start),(Color)ColorConverter.ConvertFromString(end),55);
  brush.Freeze();return brush;
 }
 void RoomCommand(string command){
  if(!ready||state=="thinking"||state=="executing"){Notify("Wait for the engine to be ready.");return;}
  Post("chat",command);
 }
 Border RoomPanel(){
  var p=new StackPanel();
  var panel=Frame54(p);
  panel.Background=PanelGlow("#EF182444","#EF091927");
  Label54(p,"Room lighting",21,White54);
  var spectrum=new LinearGradientBrush();
  spectrum.EndPoint=new Point(1,0);
  Color[] stops={Colors.DeepSkyBlue,Colors.Cyan,Colors.MediumSpringGreen,Colors.Gold,Colors.Coral,Colors.HotPink,Colors.MediumPurple};
  for(int i=0;i<stops.Length;i++)spectrum.GradientStops.Add(new GradientStop(stops[i],i/6.0));
  Mount(p,new Border{Height=4,CornerRadius=new CornerRadius(2),Margin=Gap(5,9),Background=spectrum});
  var controls=Mount(p,Matrix("* *","48 48 48"));
  string[] titles={"Anime Sync","Stop sync","Deep focus","Reading","Relax","Sleep"};
  string[] commands={"start anime sync","stop anime sync","deep focus","reading mode","relax mode","sleep mode"};
  for(int i=0;i<titles.Length;i++){
   int index=i;
   var button=Btn54(controls,titles[i],()=>RoomCommand(commands[index]));
   Grid.SetColumn(button,i%2);Grid.SetRow(button,i/2);
   if(i==0)button.Background=PanelGlow("#4B419A","#185575");
  }
  return panel;
 }
 string[] modules={"System vitals","Study","Active task","Apple Music","Notes","Calendar","Daily briefing","JEE countdown","Schedule","Activity","Weather","News"};
 string layout54="0123",preset54="Command",album54="",previous54="",last54="";
 bool full54,hidden54,history54,preview54;
 const string Ice="#83F3FF",White54="#F4FBFF",Soft="#A3BDCD",Amber="#FFB52E";
 static Thickness Gap(double h,double v){return new Thickness(h,v,h,v);}
 static T Mount<T>(Panel parent,T child,int col=0,int row=0) where T:UIElement {
  Grid.SetColumn(child,col);Grid.SetRow(child,row);parent.Children.Add(child);return child;
 }
 static Grid Matrix(string cols,string rows){
  var g=new Grid();
  foreach(string s in cols.Split(' '))g.ColumnDefinitions.Add(new ColumnDefinition{Width=s=="*"?new GridLength(1,GridUnitType.Star):new GridLength(int.Parse(s))});
  foreach(string s in rows.Split(' '))g.RowDefinitions.Add(new RowDefinition{Height=s=="*"?new GridLength(1,GridUnitType.Star):new GridLength(int.Parse(s))});
  return g;
 }
 static StackPanel Row54(Panel p){return Mount(p,new StackPanel{Orientation=Orientation.Horizontal,VerticalAlignment=VerticalAlignment.Center});}
 static TextBlock Label54(Panel p,string t,double size=16,string ink=Soft){
  return Mount(p,new TextBlock{Text=t,FontFamily=new FontFamily("Bahnschrift, Segoe UI, Nirmala UI"),FontSize=size,Foreground=ColorOf(ink),Margin=Gap(5,5),VerticalAlignment=VerticalAlignment.Center,TextWrapping=TextWrapping.Wrap});
 }
 static Button Btn54(Panel p,string t,Action act){
  var b=Mount(p,new Button{Content=t,Margin=Gap(3,4),Padding=Gap(12,8),Cursor=Cursors.Hand,FontSize=15,VerticalAlignment=VerticalAlignment.Center});
  b.Click+=(s,e)=>act();return b;
 }
 static TextBox Field54(Panel p,string hint){
  var t=Mount(p,new TextBox{ToolTip=hint,FontSize=17,Background=ColorOf("#061522"),Foreground=ColorOf(White54),CaretBrush=Brushes.White,BorderBrush=ColorOf("#215167"),Padding=Gap(10,7),Margin=Gap(4,4),VerticalContentAlignment=VerticalAlignment.Center});
  System.Windows.Automation.AutomationProperties.SetName(t,hint);return t;
 }
 static Border Frame54(UIElement content){
  return new Border{Background=PanelGlow("#F018304A","#F00A1226"),BorderBrush=ColorOf("#69436891"),BorderThickness=new Thickness(1),Padding=Gap(16,13),Margin=Gap(6,8),CornerRadius=new CornerRadius(19),Child=content};
 }
 StackPanel Card54(int i){
  var p=new StackPanel();var frame=Frame54(p);cards[modules[i]]=frame;
  var head=Matrix("* 42","42");Mount(p,head);
  var title=Row54(head);
  string[] symbols={"⌁","◷","◈","♫","✎","▣","☀","◷","◫","↗","☁","▤"};
  string[] inks={Ice,"#BDAAFF","#FFCB76","#FF95B7"};
  string accent=inks[i%4];
  var emblem=Label54(title,symbols[i],24,accent);
  emblem.FontFamily=new FontFamily("Segoe UI Symbol");emblem.Width=28;
  Label54(title,modules[i],21,White54).FontWeight=FontWeights.SemiBold;
  if(i==1||i==3)frame.Background=PanelGlow(i==1?"#ED241F47":"#EF311D39","#ED0A1326");
  var b=Btn54(head,"＋",()=>Expand54(i));Grid.SetColumn(b,1);b.ToolTip="Expand "+modules[i];
  Mount(p,new Border{Height=1,Margin=Gap(4,8),Background=ColorOf("#244A5C")});
  return p;
 }
 ScrollViewer Scroll54(UIElement p){return new ScrollViewer{Content=p,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled};}
 void Build54(){
  board=Matrix("*","76 *");board.Width=1600;board.Height=900;board.Background=ColorOf("#020B14");
  board.Resources.Add(typeof(Button),System.Windows.Markup.XamlReader.Parse(Read("buttons54")));
  var bg=Mount(board,new Rectangle{Fill=new RadialGradientBrush(Color.FromRgb(10,48,92),Color.FromRgb(3,5,17))});Grid.SetRowSpan(bg,2);
  var grid=Mount(board,new Canvas{IsHitTestVisible=false});Grid.SetRowSpan(grid,2);
  for(int i=0;i<1600;i+=50){
   grid.Children.Add(new Line{X1=i,X2=i,Y2=900,Stroke=ColorOf("#0783F3FF")});
   grid.Children.Add(new Line{Y1=i,Y2=i,X2=1600,Stroke=ColorOf("#0783F3FF")});
  }
  grid.ClipToBounds=true;grid.Opacity=Opt54("Grid",1);grid54=grid;back54=bg;
  var stars=Mount(board,new Canvas{IsHitTestVisible=false});Grid.SetRowSpan(stars,2);dust54=stars;
  var random=new Random(54);
  for(int i=0;i<150;i++)Mount(stars,new Ellipse{Width=2,Height=2,Fill=ColorOf("#5283F3FF"),Margin=new Thickness(random.Next(1600),random.Next(900),0,0)});
  Mount(board,new Border{Background=PanelGlow("#FF081427","#FF0B0D21")});
  var top=Mount(board,Matrix("248 155 * 185 302","*"));top.Margin=Gap(24,0);
  var brand=Row54(top);
  Mount(brand,new System.Windows.Shapes.Path{Data=Geometry.Parse("M0,3 L44,3 23,41 Z M9,9 L34,9 23,30 Z M18,12 L29,12 23,23 Z"),Fill=ColorOf(Ice)});
  Label54(brand,"  J A R V I S",24,White54);Label54(brand,"6.5.1",17,Ice);
  link54=Label54(top,"",14.5,Ice);Grid.SetColumn(link54,1);
  var modes=Row54(top);Grid.SetColumn(modes,2);modes.HorizontalAlignment=HorizontalAlignment.Center;
  Btn54(modes,"Intelligence",()=>Cortex60("world",true));
  Btn54(modes,"Brief",()=>{LoadBrief541(false);Brief541(false);});
  foreach(string name in new[]{"Command","Conversation","Music","Lighting","Focus","Ambient"}){
   string label=name=="Command"?"Dashboard":name=="Conversation"?"Assistant":name=="Focus"?"Study":name;
   var tab=Btn54(modes,label,()=>Layout54(name));tab.Padding=Gap(8,8);dashboardModes[name]=tab;
  }
  time54=Label54(top,"",16,White54);Grid.SetColumn(time54,3);time54.HorizontalAlignment=HorizontalAlignment.Center;
  var tools=Row54(top);Grid.SetColumn(tools,4);tools.HorizontalAlignment=HorizontalAlignment.Right;
  Btn54(tools,"Widgets",Widgets54);Btn54(tools,"Settings",Settings541);Btn54(tools,"Exit   Esc",()=>Leave54(""));
  Mount(board,new Border{Background=ColorOf("#29566A"),Height=1,VerticalAlignment=VerticalAlignment.Bottom});
  body=Mount(board,Matrix("377 * 377","*"),0,1);body.Margin=Gap(20,12);
  leftRail=new StackPanel();rightRail=new StackPanel();
  Mount(body,Scroll54(leftRail));Mount(body,Scroll54(rightRail),2);
  var middle=Mount(body,Matrix("*","* 54 186"),1);mid54=middle;
  core=new Reactor();coreBox54=Mount(middle,new Viewbox{Child=core});
  headline54=Mount(middle,new TextBlock{HorizontalAlignment=HorizontalAlignment.Center,VerticalAlignment=VerticalAlignment.Bottom,Foreground=ColorOf(White54),FontSize=39,FontFamily=new FontFamily("Bahnschrift")});
  state54=Label54(middle,"",21,Ice);Grid.SetRow(state54,1);state54.HorizontalAlignment=HorizontalAlignment.Center;
  exchange=Mount(middle,new StackPanel{Margin=Gap(23,0)},0,2);
  dialog54=Field54(exchange,"Conversation");dialog54.IsReadOnly=true;dialog54.Background=Brushes.Transparent;dialog54.BorderThickness=new Thickness(0);dialog54.TextWrapping=TextWrapping.Wrap;dialog54.VerticalScrollBarVisibility=ScrollBarVisibility.Auto;dialog54.FontSize=20;
  var bar=Mount(exchange,Matrix("* 86 104 90 82","56"));
  query54=Field54(bar,"Type a command and press Enter");
  var hint=Label54(bar,"Type a command…",16,Soft);hint.IsHitTestVisible=false;hint.Margin=Gap(15,0);
  query54.TextChanged+=(s,e)=>hint.Visibility=query54.Text.Length==0?Visibility.Visible:Visibility.Collapsed;
  query54.KeyDown+=(s,e)=>{if(e.Key==Key.Enter){Send54();e.Handled=true;}};
  var send=Btn54(bar,"Send",Send54);HighlightControl(send,true);Grid.SetColumn(send,1);
  talk54=Btn54(bar,"Talk",Talk);Grid.SetColumn(talk54,2);
  mute54=Btn54(bar,"Mute",ToggleMic);Grid.SetColumn(mute54,3);
  Grid.SetColumn(Btn54(bar,"Stop",()=>Post("silence")),4);
  var more=Row54(exchange);more.HorizontalAlignment=HorizontalAlignment.Center;
  Btn54(more,"⌘  Palette",Palette61);Btn54(more,"History",()=>{history54=!history54;Layout54(history54?"Conversation":"Command");});
  Btn54(more,"Screen analysis",Screen54);Btn54(more,"Aurora",()=>Leave54("expanded"));Btn54(more,"Compact",()=>Leave54("compact"));

  Btn54(more,"Copy",()=>{try{Clipboard.SetText(dialog54.SelectedText==""?dialog54.Text:dialog54.SelectedText);}catch{Notify("Clipboard busy");}});
  MakeWidgets54();Widgets541();roomControls=RoomPanel();StudioInit();
  sheet=Mount(board,Frame54(null),0,1);sheet.Width=570;sheet.HorizontalAlignment=HorizontalAlignment.Right;sheet.Background=ColorOf("#FD091320");sheet.Margin=Gap(22,18);
  Layout54("Command");
 }
 Canvas grid54,dust54;Rectangle back54;Grid mid54;Viewbox coreBox54;
 void Layout54(string name){
  foreach(var card in cards.Values){var parent=card.Parent as Panel;if(parent!=null)parent.Children.Remove(card);}
  page541="";autoRead=false;if(sheet!=null){sheet.Width=570;sheet.Visibility=Visibility.Collapsed;sheet.Child=null;}
  leftRail.Children.Clear();rightRail.Children.Clear();preset54=name;
  bool normal=name=="Command",chat=name=="Conversation",focus=name=="Focus";
  if(!chat)history54=false;
  body.ColumnDefinitions[0].Width=new GridLength(normal?377:focus?460:0);
  body.ColumnDefinitions[2].Width=new GridLength(normal?377:0);
  if(normal)for(int j=0;j<layout54.Length;j++)(j<2?leftRail:rightRail).Children.Add(cards[modules[layout54[j]-48]]);
  foreach(var entry in dashboardModes)HighlightControl(entry.Value,entry.Key==name);
  if(normal&&Opt54("Room controls",1)>0)rightRail.Children.Add(roomControls);
  if(focus)leftRail.Children.Add(cards["Study"]);
  exchange.Visibility=normal||chat?Visibility.Visible:Visibility.Collapsed;
  mid54.RowDefinitions[2].Height=new GridLength(chat?320:normal?190:0);
  dialog54.TextAlignment=chat?TextAlignment.Left:TextAlignment.Center;
  dialog54.Height=chat?201:72;dialog54.FontSize=chat?23:18;
  SetStudio(name);
  if(!preview54&&!Reduced54)body.BeginAnimation(OpacityProperty,new DoubleAnimation(.35,1,TimeSpan.FromSeconds(.28)));
 }
 void Send54(){
  var t=query54.Text.Trim();if(t==""||!ready)return;
  if((state=="thinking"||state=="executing")&&(phase541=="Understanding"||phase541=="Executing"||phase541=="Verifying playback")){Notify("A command is running. Stop it or wait for the reply.");return;}
  if(t.Contains("sk-omni_")){query54.Clear();return;}
  PassFocus();Post("chat",t);query54.Clear();
 }
}

