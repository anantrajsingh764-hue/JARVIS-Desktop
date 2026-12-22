using System;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Diagnostics;
using Forms=System.Windows.Forms;
partial class JarvisOrb {
 TextBlock screenText54;
 StackPanel Sheet54(string title){
  page541="";var p=new StackPanel();
  var row=Row54(p);Btn54(row,"‹  Dashboard",()=>Layout54("Command"));Label54(row,title,21,Ice);
  sheet.Child=Scroll54(p);sheet.Visibility=Visibility.Visible;return p;
 }
 void Expand54(int i){
  Layout54("Command");var p=Sheet54("Widget");
  var card=cards[modules[i]];var host=card.Parent as Panel;if(host!=null)host.Children.Remove(card);
  Mount(p,card);
 }
 void Screen54(){
  var p=Sheet54("Screen analysis");
  Label54(p,"Request analysis by voice or in the command box. Desktop navigation temporarily hides this window.");
  screenText54=Label54(p,"",18,White54);
  Btn54(p,"Stop and return",()=>{Post("silence");Layout54("Command");});
 }
 void Widgets54(){
  Layout54("Command");var p=Sheet54("Widgets");
  Label54(p,"Slots 1 and 2 appear on the left. Additional widgets scroll on the right.");
  Label54(p,"Drag card headings to swap. Right-click a heading to fold. Size controls change card scale.");
  foreach(char c in layout54+"0123456789:;".Where(c=>!layout54.Contains(c)).Aggregate("",(s,c)=>s+c)){
   int i=layout54.IndexOf(c);var row=Row54(p);
   Label54(row,(i<0?"–":(i+1).ToString())+"   "+modules[c-48],17,White54).Width=145;
   Btn54(row,i<0?"Show":"Hide",()=>{layout54=i<0?layout54+c:layout54.Remove(i,1);Save54();Widgets54();});
   if(i>=0){
    foreach(int delta in new[]{-1,1}){
     int n=i+delta;if(n>=0&&n<layout54.Length)Btn54(row,delta<0?"↑":"↓",()=>{layout54=layout54.Remove(i,1).Insert(n,c.ToString());Save54();Widgets54();});
    }
    Btn54(row,"Open",()=>Expand54(c-48));
    var sizing=Row54(p);int n541=c-48;string key="size"+n541;
    Btn54(sizing,"Fold / unfold",()=>{var content=(StackPanel)cards[modules[n541]].Child;var tag="fold"+n541;opts[tag]=Option(tag,false)?0:1;for(int k=1;k<content.Children.Count;k++)content.Children[k].Visibility=Option(tag,false)?Visibility.Collapsed:Visibility.Visible;Save54();});
    foreach(double size in new[]{.8,.9,1.0})Btn54(sizing,size.ToString("P0"),()=>{opts[key]=size;cards[modules[n541]].Child.SetValue(FrameworkElement.LayoutTransformProperty,new System.Windows.Media.ScaleTransform(size,size));Save54();});
   }
  }
  Btn54(p,"Restore layout",()=>{layout54="0123";Save54();Widgets54();});
 }
 void Range54(StackPanel p,string key,double def,double min,double max,double step){
  var row=Row54(p);Label54(row,key,16,White54).Width=165;
  var slider=Mount(row,new Slider{Minimum=min,Maximum=max,Value=Opt54(key,def),TickFrequency=step,IsSnapToTickEnabled=true,Width=215,ToolTip=key});
  var value=Label54(row,slider.Value.ToString("0.##"),16,Ice);
  slider.ValueChanged+=(s,e)=>{opts[key]=slider.Value;value.Text=slider.Value.ToString("0.##");DelaySave54();};
  if(key=="Ctrl + Alt + F")slider.ValueChanged+=(s,e)=>{Bind54();if(!shortcut54)value.Text="Busy";};
 }
 void Flag54(StackPanel p,string key,bool def){
  var b=Btn54(p,"",()=>{opts[key]=1-Opt54(key,def?1:0);Save54();});
  var content=Matrix("* 56","25");content.Width=440;b.Content=content;
  Label54(content,key,16,White54).Margin=Gap(2,1);
  var dot=new Border{Width=16,Height=16,CornerRadius=new CornerRadius(8),Background=ColorOf(White54),Margin=Gap(3,0)};
  var pill=Mount(content,new Border{Width=44,Height=22,CornerRadius=new CornerRadius(11),Child=dot},1);
  Action update=()=>{
   bool on=Option(key,def);
   dot.HorizontalAlignment=on?HorizontalAlignment.Right:HorizontalAlignment.Left;
   pill.Background=ColorOf(on?"#008D9F":"#476070");
   System.Windows.Automation.AutomationProperties.SetName(b,key+(on?" on":" off"));
  };update();b.Click+=(s,e)=>update();
 }
 void Settings54(){
  Layout54("Command");var p=Sheet54("Appearance   /   6.5.1 FUSION");
  Label54(p,"APPEARANCE",16,Amber);
  Range54(p,"Particles",9000,2000,18000,1000);Range54(p,"Core scale",1,.65,1.08,.01);Range54(p,"Glow",1,.2,1.5,.05);Range54(p,"Animation speed",1,.2,2,.1);Range54(p,"Atmosphere",1,0,1,.1);Flag54(p,"Blue accent",false);
  Label54(p,"Orb palette    0 Default   1 Cyan   2 Midnight   3 Arc   4 Crimson   5 Purple   6 Emerald   7 Silver");
  Range54(p,"Orb palette",0,0,7,1);
  Flag54(p,"Room controls",true);
  Label54(p,"STARK",16,Amber);Range54(p,"Ring speed",1,0,3,.1);Range54(p,"Filaments",18,4,36,2);Range54(p,"Grid",1,0,1,.1);Flag54(p,"Entrance",true);
  Label54(p,"Monitor 0 follows the pointer");Range54(p,"Monitor",0,0,Forms.Screen.AllScreens.Length,1);Btn54(p,"Move to display",Place54);
  Label54(p,"AUDIO",16,Amber);Range54(p,"Sensitivity",1,.2,3,.1);Range54(p,"Smoothing",.65,.1,.95,.05);Flag54(p,"Music reaction",true);Flag54(p,"Album colours",true);
  Label54(p,"PERFORMANCE",16,Amber);Flag54(p,"Automatic quality",true);Flag54(p,"High quality",false);Flag54(p,"Battery saver",false);Flag54(p,"Reduced motion",!SystemParameters.ClientAreaAnimation);Range54(p,"Maximum FPS",45,10,60,5);
  Label54(p,"GENERAL",16,Amber);
  Range54(p,"Ctrl + Alt + F",11,1,12,1);
  Label54(p,"Startup   0 Stark   /   1 Aurora   /   2 Compact");Range54(p,"Startup",0,0,2,1);
  Btn54(p,"Diagnostics",Diagnostics541);
  Btn54(p,"Restore defaults",()=>{opts.Clear();Bind54();Save54();Settings54();});
  Btn54(p,"Compact Orb",()=>Leave54("compact"));Btn54(p,"Return to Aurora",()=>Leave54("expanded"));Btn54(p,"Quit Jarvis",Quit);
 }
}

