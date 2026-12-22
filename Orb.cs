using System;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows;
using System.IO;

public static class Art {
 const double P=Math.PI;
 const int N=704;
 static float[] a;
 static void Add(int i,double v,double r,double g,double b){
    a[i]+=(float)(r*v);a[i+1]+=(float)(g*v);a[i+2]+=(float)(b*v);
 }
 static void Plot(double x,double y,double v,double r,double g,double b){
    x=x*2+352;y=y*2+352;int X=(int)x,Y=(int)y;if(X<1||X>=N-2||Y<1||Y>=N-2)return;
    x-=X;y-=Y;int i=(Y*N+X)*3;
    Add(i,v*(1-x)*(1-y),r,g,b);Add(i+3,v*x*(1-y),r,g,b);Add(i+3*N,v*(1-x)*y,r,g,b);Add(i+3*N+3,v*x*y,r,g,b);
 }
 static double sq(double x){return x*x;}
 static double wave(double t){return .5+.5*Math.Sin(t);}
 static double G(double x){return Math.Exp(-x*x);}
 public static BitmapSource Draw(int k){
    a=new float[N*N*3]; var random=new Random(31+k);
    if(k==0){
     for(int y=0;y<N;y++)for(int x=0;x<N;x++){
       double u=(x-352)/2.0,v=(y-352)/2.0,r=Math.Sqrt(u*u+v*v)/119,t=Math.Atan2(v,u);
       double c=wave(2.0*t-.3),h=wave(t-1.35),w=wave(3*t+1.9);
       double z=G((r-.96)/.15)*.52+G((r-1)/.025)*.75+G((r-1)/.37)*.13;
       z*=.35+.85*w;
       int i=(y*N+x)*3;
       Add(i,z,.065+.34*c,.23+.72*h,1.65);
       if(r<1){
        double depth=Math.Sqrt(1-r*r);
        Add(i,.26+.74*r,.009+.055*c,.035+.10*h,.15+.23*c);
        // Refracted band around the dark center of the lens.
        double caustic=G((depth-.38-.13*Math.Sin(3*t+.25))/.14);
        Add(i,.32*caustic,.18,.5+.35*h,1.0);
        Add(i,.42*G((r-.88)/.13)*sq(wave(t+.8)),.55,.15,1);
        Add(i,G((u+53)/48)*G((v+62)/38)*.68,.01,.78,1.15);
        Add(i,G((u-52)/57)*G((v-67)/35)*.8,.49,.15,1);
       }
     }
    }
    if(k==5){
      // Fixed glass and studio reflections above the moving filaments.
      for(int y=0;y<N;y++)for(int x=0;x<N;x++){
        double u=(x-352)/238.0,v=(y-352)/238.0,r=Math.Sqrt(u*u+v*v);
        if(r>1.2)continue;
        int i=(y*N+x)*3;
        double t=Math.Atan2(v,u);
        double edge=G((r-.997)/.0065), a1=G((t+2.07)/.63),a2=G((t-.63)/.47),a3=G((t-2.17)/.42);
        Add(i,edge*(.32+2.3*a1+1.7*a2+2.45*a3),.58,.91,1.38);
        Add(i,G((r-.966)/.019)*(.05+1.7*a1+1.1*a2+.84*a3),.14,.72,1.2);
        if(r<1){
          double z=Math.Sqrt(1-r*r),h=2*z*z-1;
          double rx=2*z*u,ry=2*z*v;
          double ax=rx*.85-ry*.526,b=ry*.85+rx*.526;
          double soft=G((b+.924)/.104)*G(ax/.72);
          double panel=G((b+.866)/.042)*G(ax/.5)*Math.Max(0,h+.05);
          double thin=G((b+.84)/.009)*G((ax+.04)/.55)*Math.Max(0,h+.15);
          Add(i,.38*soft+1.7*panel+.6*thin,.61,.92,1);
          Add(i,G((r-.81)/.052)*G((t-1.08)/.43)*.83,.41,.28,1);
          Add(i,G((r-.934)/.012)*G((t-2.0)/.4)*1.8,.3,.9,1);
          Add(i,G((h+.43)/.18)*G((t+.48)/.43)*.73,.19,.46,1);
          Add(i,G((h-.24)/.19)*G((t+2.89)/.18)*.74,.13,.78,1);
        }
        double X=u+.543,Y=v+.835;
        Add(i,1.8*G(X/.061)*G(Y/.043)+.9*G(X/.22)*G(Y/.004)+1.7*G(Y/.109)*G(X/.004),.85,.98,1);
      }
    }
    if(k==1||k==2){
      for(int layer=0;layer<4;layer++){
        double l=layer*1.71+k*2.4;
        for(int i=0;i<2500;i++){
          double t=i*2*P/2500,ct=Math.Cos(t),st=Math.Sin(t);
          double c=wave(t*2+l),h=wave(t+1.2+l*.5);
          double b1=Math.Sin(t*3+l),b2=Math.Sin(t*2-1.6*l);
          double strength=.1+sq(wave(3*t+l+.3))*1.3;
          for(int m=0;m<68;m++){
           double q=m/67.0;
           double r=112+9*b1+4*b2+3*Math.Sin(5*t+l+q*2)-q*(18+14*Math.Cos(t*3+2*l)+9*b2)+6*Math.Sin(t*2+l*4+3*q);
           double light=(.034+.042*sq(1-q)+.35*G(q/.024))*strength;
           if(m%8==0)light*=2.1;
           if(k==1)Plot(ct*r,st*r,light,.10+.19*c,.58+.46*h,1.3);
           else Plot(ct*r,st*r,light*.83,.21+.62*c,.17+.42*h,1.52);
          }
        }
      }
    }
    if(k==3){
     for(int m=0;m<95;m++){
      double q=m/94.0;
      for(int j=0;j<1200;j++){
        double x=j/600.0-1,u=x*117;
        double y=Math.Sqrt(1-x*x)*(-.08+.31*Math.Sin(4*x+q*3.2)+.48*(q-.5)+.10*Math.Sin(8*x-4*q));
        double v=115*y;
        double z=.14+.26*sq(wave(4*x-q*4))+.5*G((q-.52)/.07);
        if(m%4==0)z*=2.0;
        Plot(u,v,z,.18+q*.52,.95-.45*q,1.26);
      }
     }
    }
    if(k==4){
     for(int j=0;j<8100;j++){
       double t=2*P*random.NextDouble(),r=119*Math.Sqrt(1-sq(random.NextDouble()));
       if(j%9==0)r+=32*random.NextDouble();
       double z=random.NextDouble(),x=r*Math.Cos(t),y=r*Math.Sin(t);
       Plot(x,y,z*.92,.56,.87,1.32);
       if(z>.94){
        for(int u=-3;u<=3;u++)for(int v=-3;v<=3;v++)Plot(x+u*.5,y+v*.5,G(Math.Sqrt(u*u+v*v)/1.25)*z,.62,.92,1.13);
       }
     }
    }
    byte[] pixels=new byte[N*N*4];
    for(int i=0;i<N*N;i++){
      double r=a[i*3],g=a[i*3+1],b=a[i*3+2];
      if(b>1.8){r+=(b-1.8)*.19;g+=(b-1.8)*.16;}
      int B=(int)(255*(1-Math.Exp(-b))),G0=(int)(255*(1-Math.Exp(-g))),R=(int)(255*(1-Math.Exp(-r)));
      pixels[i*4]=(byte)B; pixels[i*4+1]=(byte)G0; pixels[i*4+2]=(byte)R;
      pixels[i*4+3]=(byte)Math.Max(B,Math.Max(G0,R));
    }
    a=null;
    var src=BitmapSource.Create(N,N,96,96,PixelFormats.Pbgra32,null,pixels,N*4);src.Freeze();return src;
 }
#if ICON
 public static void Main(){
   var v=new DrawingVisual();
   using(var d=v.RenderOpen()){
     d.DrawRoundedRectangle(new SolidColorBrush(Color.FromRgb(9,14,34)),null,new Rect(0,0,256,256),57,57);
     for(int i=0;i<6;i++)d.DrawImage(Draw(i),new Rect(-21,-21,298,298));
   }
   var rt=new RenderTargetBitmap(256,256,96,96,PixelFormats.Pbgra32);rt.Render(v);
   var png=new PngBitmapEncoder();png.Frames.Add(BitmapFrame.Create(rt));var m=new MemoryStream();png.Save(m);
   using(var f=new BinaryWriter(File.Create("Orb.ico"))){
    f.Write(new byte[]{0,0,1,0,1,0,0,0,0,0,1,0,32,0});f.Write((int)m.Length);f.Write(22);f.Write(m.ToArray());
   }
 }
#endif
}


