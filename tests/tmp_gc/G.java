import java.util.*;
/** A game with a lot of long-lived things and steady garbage, 60 frames a second. Prints how late the frames came. */
public class G { static Object[] keep; static volatile Object sink;
 public static void main(String[] a) throws Exception { int live=Integer.parseInt(a[0]); keep=new Object[live*1024/2]; Random r=new Random(1);
  for(int i=0;i<keep.length;i++) keep[i]=node(r);
  long end=System.nanoTime()+18_000_000_000L; List<Double> t=new ArrayList<>(); long last=System.nanoTime();
  while(System.nanoTime()<end){ for(int i=0;i<700;i++) sink=node(r); for(int i=0;i<40;i++) keep[r.nextInt(keep.length)]=node(r); Thread.sleep(12); long n=System.nanoTime(); t.add((n-last)/1e6); last=n; }
  Collections.sort(t); System.out.printf("frames %d median %.1f p99 %.1f worst %.1f over30ms %d%n",t.size(),t.get(t.size()/2),t.get(t.size()*99/100),t.get(t.size()-1),t.stream().filter(x->x>30).count()); }
 static Object node(Random r){ Object[] o=new Object[60]; for(int i=0;i<60;i++) o[i]=new int[]{i,i}; return o; } }
