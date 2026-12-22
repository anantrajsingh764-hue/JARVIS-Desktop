using System;
using System.Windows;
using System.Windows.Media;
using System.Windows.Controls;
using System.Windows.Media.Media3D;
using System.Windows.Shapes;

class Reactor : Grid {
 Viewport3D space=new Viewport3D{ClipToBounds=false,IsHitTestVisible=false};
 readonly ScaleTransform breathing=new ScaleTransform(),contraction=new ScaleTransform();
 AxisAngleRotation3D spin=new AxisAngleRotation3D(new Vector3D(.19,1,.24),0);
 SolidColorBrush tint=new SolidColorBrush(Colors.Cyan);
 DrawingGroup lines=new DrawingGroup();
 double[] fft=new double[128];
 int count;
 public double speed=1,rings=1,gain=1,smooth=.65,glow=1;
 public int streams=16;
 public Color accent=Colors.Cyan;
 double time,phase,energy;
 readonly StreamGeometry[] instruments=new StreamGeometry[8];
 void Calibrate(){
  for(int k=0;k<8;k++){
   var geo=new StreamGeometry();
   using(var c=geo.Open()){
    double r=250+(k/2)*27;
    for(int j=0;j<360;j++){
     double a=j*Math.PI/180;
     if(k<6){
      bool ticks=k/2==1;
      if(!ticks&&j%60>=(k==0||k==1?42:24))continue;
      if((ticks?j%10==0:j%120<8)!=(k%2==1))continue;
      c.BeginFigure(Orbit(a,r),false,false);
      c.LineTo(ticks?Orbit(a,r+(j%10==0?12:4)):Orbit(a+.018,r),true,false);
     }else{
      var p=new Point(394*Math.Cos(a),108*Math.Sin(a));
      if((k==6)!=(j<180)||p.Y<0&&p.X*p.X+p.Y*p.Y<56200)continue;
      c.BeginFigure(p,false,false);c.LineTo(new Point(394*Math.Cos(a+.018),108*Math.Sin(a+.018)),true,false);
     }
    }
   }
   geo.Freeze();instruments[k]=geo;
  }
 }
 public Reactor(){
  Calibrate();
  RenderTransformOrigin=space.RenderTransformOrigin=new Point(.5,.5);RenderTransform=breathing;space.RenderTransform=contraction;
  Width=920;Height=660;IsHitTestVisible=false;
  var halo=new RadialGradientBrush();
  halo.GradientStops.Add(new GradientStop(Colors.Transparent,0));
  halo.GradientStops.Add(new GradientStop(Color.FromArgb(85,45,142,255),.7));
  halo.GradientStops.Add(new GradientStop(Colors.Transparent,1));
  halo.Freeze();
  Children.Add(new Ellipse{Width=656,Height=656,Fill=halo});
  Children.Add(new Ellipse{Width=474,Height=474,Fill=new RadialGradientBrush{GradientStops={
   new GradientStop(Color.FromArgb(160,58,82,220),0),new GradientStop(Color.FromArgb(205,10,15,74),.63),
   new GradientStop(Color.FromArgb(174,57,51,180),.93),new GradientStop(Color.FromArgb(220,45,220,255),1)}}});
  space.Width=space.Height=520;
  space.Camera=new PerspectiveCamera(new Point3D(0,0,4),new Vector3D(0,0,-1),new Vector3D(0,1,0),32);
  Children.Add(space);
  Children.Add(new Rectangle{Fill=new DrawingBrush(lines){ViewboxUnits=BrushMappingMode.Absolute,Viewbox=new Rect(-460,-330,920,660)}});
 }
 public void Density(int n){
  if(n==count)return;
  count=n;
  var group=new Model3DGroup();
  group.Children.Add(new AmbientLight(Color.FromRgb(38,56,76)));
  group.Children.Add(new DirectionalLight(Colors.White,new Vector3D(.4,-.5,-1)));
  var rand=new Random(54);
  var mesh=new MeshGeometry3D();
  for(int i=0;i<n;i++){
   double y=2*rand.NextDouble()-1,a=rand.NextDouble()*6.283,r=Math.Sqrt(1-y*y),f=1-.46*Math.Pow(rand.NextDouble(),5);
   var normal=new Vector3D(r*Math.Cos(a),y,r*Math.Sin(a));
   var p=new Point3D()+normal*f;
   var u=Vector3D.CrossProduct(normal,new Vector3D(0,1,0));u.Normalize();
   var v=Vector3D.CrossProduct(normal,u);
   double size=.0025+.0055*rand.NextDouble();u*=size;v*=size;
   mesh.Positions.Add(p+v);mesh.Positions.Add(p-u-v);mesh.Positions.Add(p+u-v);
   for(int j=0;j<3;j++)mesh.Normals.Add(normal);
  }
  mesh.Freeze();
  var mat=new DiffuseMaterial(tint);
  group.Children.Add(new GeometryModel3D(mesh,mat){BackMaterial=mat,Transform=new RotateTransform3D(spin)});
  space.Children.Clear();space.Children.Add(new ModelVisual3D{Content=group});
 }
 static Point Orbit(double a,double r){return new Point(r*Math.Cos(a),r*Math.Sin(a));}
 Pen Ink(double alpha,double width){var b=new SolidColorBrush(tint.Color){Opacity=Math.Min(1,alpha*glow)};b.Freeze();return new Pen(b,width);}
 public void Frame(double dt,string mode,float[] bands,double level,bool reduced,double intro){
  double rate=mode=="thinking"?3:mode=="listening"?1.8:mode=="idle"?.55:1;
  time+=reduced?0:dt*speed*rate;phase+=reduced?0:dt*speed*rings*rate;
  energy+=(Math.Min(1,level*gain)-energy)*.24;
  var goal=mode=="executing"?Color.FromRgb(255,196,104):mode=="processing"?Colors.DodgerBlue:mode=="disconnected"?Colors.SlateGray:mode=="thinking"?Color.FromRgb(144,136,255):mode=="error"?Color.FromRgb(255,97,116):mode=="muted"?Colors.LightSteelBlue:mode=="speaking"?Colors.Aquamarine:mode=="listening"?Color.FromRgb(120,250,255):accent;
  double lerp=reduced?1:Math.Min(1,.18+dt*6);
  var old=tint.Color;
  tint.Color=Color.FromRgb((byte)(old.R+(goal.R-old.R)*lerp),(byte)(old.G+(goal.G-old.G)*lerp),(byte)(old.B+(goal.B-old.B)*lerp));
  spin.Angle=time*12;
  double size=.38+.62*Math.Min(1,intro*2)+(reduced?0:.012*Math.Sin(time*2)+energy*.048);
  breathing.ScaleX=breathing.ScaleY=size;
  space.Opacity=Math.Min(1,glow*(mode=="disconnected"?.34:.95));
  contraction.ScaleX=contraction.ScaleY=mode=="thinking"?.83:1;
  using(var dc=lines.Open()){
   var fine=Ink(.34,1);var bright=Ink(.9,1.6);var gold=new Pen(Brushes.Orange,mode=="executing"?5:2.6);
   var mark=Ink(.54,1.4);
   var rim=new Pen(new LinearGradientBrush(Color.FromRgb(71,231,255),Color.FromRgb(148,102,255),35),5);
   rim.DashStyle=new DashStyle(new double[]{12,2,2,2,2,8},0);
   dc.PushTransform(new RotateTransform(-phase*3));
   dc.DrawEllipse(null,rim,new Point(),290,290);
   dc.Pop();
   for(int k=0;k<96;k++){
    double a=k*Math.PI/48+phase*.06,r=304+energy*9;
    dc.DrawLine(k%12==0?bright:mark,Orbit(a,r),Orbit(a,r+(k%12==0?15:4)));
   }
   for(int k=0;k<streams;k++){
    var path=new StreamGeometry();
    using(var c=path.Open()){
     for(int j=0;j<=112;j++){
      double b=Math.PI*j/112,a=k*6.283/streams+time*.32+1.1*Math.Sin(3*b+time*.5+k%3);
      double x=Math.Sin(b)*Math.Cos(a),y=Math.Cos(b),z=Math.Sin(b)*Math.Sin(a),q=905/(4-z);
      var p=new Point((x*.96-y*.28)*q,(x*.28+y*.96)*q);
      if(j==0)c.BeginFigure(p,false,false);else c.LineTo(p,true,true);
     }
    }
    path.Freeze();dc.DrawGeometry(null,Ink((.39+.27*Math.Cos(k*6.283/streams+time*.32)+energy*.2),1.1),path);
   }
   dc.PushOpacity(Math.Min(1,Math.Max(0,3*intro-1)));
   for(int k=0;k<3;k++){
    double r=250+k*27;
    dc.DrawEllipse(null,Ink(.24,.8),new Point(),r,r);
    dc.PushTransform(new RotateTransform(phase*(k==0?12:k==1?-7:4)));
    dc.DrawGeometry(null,k==0?bright:fine,instruments[k*2]);
    dc.DrawGeometry(null,k==1?Ink(.8,1.6+energy*2):gold,instruments[k*2+1]);
    dc.Pop();
   }
   dc.PushTransform(new RotateTransform(-19+5*Math.Sin(phase*.4)));
   dc.DrawGeometry(null,bright,instruments[6]);dc.DrawGeometry(null,fine,instruments[7]);
   double pulse=phase*1.26;var center=new Point(394*Math.Cos(pulse),108*Math.Sin(pulse));
   if(center.Y>=0||center.X*center.X+center.Y*center.Y>=56200){
    dc.DrawEllipse(Ink(.28,1).Brush,null,center,13,13);dc.DrawEllipse(Brushes.White,null,center,4,4);
   }
   dc.Pop();
   dc.DrawEllipse(new RadialGradientBrush(Color.FromArgb(95,0,201,255),Colors.Transparent),null,new Point(),430,42);
   var white=new Pen(Brushes.White,1.4);var halo=Ink(.2,7);
   dc.DrawLine(fine,new Point(-452,0),new Point(452,0));
   var wave=new StreamGeometry();using(var c=wave.Open())for(int i=0;i<128;i++){
    double x=(i-63.5)*5.3,f=Math.Abs(x)/340,b=f*30;
    int j=(int)b;
    double amp=bands==null?energy:gain*(bands[j]*(1-b+j)+bands[j+1]*(b-j));
    fft[i]+=(Math.Min(1,amp)-fft[i])*(amp>fft[i]?.62:1-smooth);
    double h=1+(1-f*f)*(2+Math.Min(105,fft[i]*110))*(.64+.36*Math.Cos(i*2.5+time*4));
    var p=new Point(x,h);var q=new Point(x,-h);
    c.BeginFigure(p,false,false);c.LineTo(q,true,false);
   }
   wave.Freeze();dc.DrawGeometry(null,halo,wave);dc.DrawGeometry(null,bright,wave);
   dc.PushTransform(new ScaleTransform(1,.66));dc.DrawGeometry(null,white,wave);dc.Pop();
   dc.Pop();
  }
 }
}

