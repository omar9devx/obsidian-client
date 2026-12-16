package org.lwjgl.opengl;
import java.nio.ByteBuffer;
public class GL11C {
 public static int draws=0;
 public static int glGetInteger(int n){return 0;}
 public static boolean glIsEnabled(int n){return false;}
 public static void glEnable(int n){} public static void glDisable(int n){}
 public static int glGenTextures(){return 7;}
 public static void glBindTexture(int a,int b){} public static void glTexParameteri(int a,int b,int c){}
 public static void glTexImage2D(int a,int b,int c,int d,int e,int f,int g,int h,ByteBuffer i){}
 public static void glDrawArrays(int a,int b,int c){draws++;} public static void glBlendFunc(int a,int b){}
}
