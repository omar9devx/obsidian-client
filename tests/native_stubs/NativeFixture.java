import org.lwjgl.glfw.GLFW;
import org.lwjgl.opengl.GL11C;
public class NativeFixture {
 public static void main(String[] args) {
  GLFW.glfwSwapBuffers(1L);
  if (GL11C.draws != 2) throw new AssertionError("FPS text should be batched: " + GL11C.draws);
  GLFW.shift=1; GLFW.glfwSwapBuffers(1L);
  if (GLFW.mode != 212993) throw new AssertionError("Cursor was not released");
  GLFW.shift=0; GLFW.mouse=1; GLFW.glfwSwapBuffers(1L);
  GLFW.mouse=0; GLFW.glfwSwapBuffers(1L);
  GLFW.x=400; GLFW.y=480; GLFW.mouse=1; GLFW.glfwSwapBuffers(1L);
  GLFW.mouse=0; GLFW.glfwSwapBuffers(1L);
  GLFW.shift=1; GLFW.glfwSwapBuffers(1L);
  if (GLFW.mode != 212995) throw new AssertionError("Cursor was not restored");
  System.out.println("NATIVE_GUI_DRAWN");
 }
}
