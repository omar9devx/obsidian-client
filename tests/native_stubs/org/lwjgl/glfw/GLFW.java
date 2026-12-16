package org.lwjgl.glfw;
public class GLFW {
 public static int shift, mouse, mode=212995; public static double x=400,y=330;
 public static void glfwSwapBuffers(long w) {}
 public static int glfwGetKey(long w,int k) { return k==344?shift:0; }
 public static int glfwGetMouseButton(long w,int b){return mouse;}
 public static int glfwGetInputMode(long w,int m){return mode;}
 public static void glfwSetInputMode(long w,int m,int v){mode=v;}
 public static void glfwGetCursorPos(long w,double[] a,double[] b){a[0]=x;b[0]=y;}
 public static void glfwGetWindowSize(long w,int[] a,int[] b){a[0]=1280;b[0]=720;}
 public static void glfwGetFramebufferSize(long w,int[] a,int[] b){a[0]=1280;b[0]=720;}
}
