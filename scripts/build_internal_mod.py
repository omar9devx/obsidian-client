#!/usr/bin/env python3
"""Build the universal, zero-conflict ObsidianClient internal core mod JAR.

Produces Java 5 (major 49) bytecode compatible with Java 8, 17, 21, and 25,
supporting Fabric (preLaunch + client), Quilt, Forge, and NeoForge on MC 1.20+.
"""
from __future__ import annotations

import struct
import subprocess
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_JAR = ROOT / "launcher" / "assets" / "obsidianclient-core-internal.jar"


class ClassBuilder:
    """Minimal, exact JVM ClassFile assembler (major version 49, no StackMapTable needed)."""

    def __init__(self, this_class: str, super_class: str = "java/lang/Object", interfaces: list[str] | None = None):
        self.this_class = this_class
        self.super_class = super_class
        self.interfaces = interfaces or []
        self.cp: list[bytes] = [b""]  # 1-indexed
        self.cp_map: dict[tuple, int] = {}
        self.fields: list[bytes] = []
        self.methods: list[bytes] = []
        self.class_attrs: list[bytes] = []

        self.this_idx = self.cls(this_class)
        self.super_idx = self.cls(super_class)
        self.iface_idxs = [self.cls(i) for i in self.interfaces]

    def _add(self, key: tuple, raw: bytes, wide: bool = False) -> int:
        if key in self.cp_map:
            return self.cp_map[key]
        idx = len(self.cp)
        self.cp.append(raw)
        if wide:
            self.cp.append(b"")
        self.cp_map[key] = idx
        return idx

    def utf8(self, s: str) -> int:
        b = s.encode("utf-8")
        return self._add(("utf8", s), b"\x01" + struct.pack(">H", len(b)) + b)

    def cls(self, name: str) -> int:
        u = self.utf8(name)
        return self._add(("cls", name), b"\x07" + struct.pack(">H", u))

    def string(self, s: str) -> int:
        u = self.utf8(s)
        return self._add(("str", s), b"\x08" + struct.pack(">H", u))

    def int_const(self, val: int) -> int:
        return self._add(("int", val), b"\x03" + struct.pack(">i", val))

    def long_const(self, val: int) -> int:
        return self._add(("long", val), b"\x05" + struct.pack(">q", val), wide=True)

    def nat(self, name: str, desc: str) -> int:
        n = self.utf8(name)
        d = self.utf8(desc)
        return self._add(("nat", name, desc), b"\x0c" + struct.pack(">HH", n, d))

    def fieldref(self, owner: str, name: str, desc: str) -> int:
        c = self.cls(owner)
        nt = self.nat(name, desc)
        return self._add(("fref", owner, name, desc), b"\x09" + struct.pack(">HH", c, nt))

    def methodref(self, owner: str, name: str, desc: str) -> int:
        c = self.cls(owner)
        nt = self.nat(name, desc)
        return self._add(("mref", owner, name, desc), b"\x0a" + struct.pack(">HH", c, nt))

    def imethodref(self, owner: str, name: str, desc: str) -> int:
        c = self.cls(owner)
        nt = self.nat(name, desc)
        return self._add(("imref", owner, name, desc), b"\x0b" + struct.pack(">HH", c, nt))

    def add_field(self, access: int, name: str, desc: str) -> None:
        self.fields.append(struct.pack(">HHHH", access, self.utf8(name), self.utf8(desc), 0))

    def add_method(
        self,
        access: int,
        name: str,
        desc: str,
        code: bytes,
        max_stack: int = 8,
        max_locals: int = 8,
        exc_table: list[tuple[int, int, int, str | None]] | None = None,
    ) -> None:
        exc_table = exc_table or []
        exc_bytes = bytearray()
        for start_pc, end_pc, handler_pc, catch_type in exc_table:
            ct = self.cls(catch_type) if catch_type else 0
            exc_bytes += struct.pack(">HHHH", start_pc, end_pc, handler_pc, ct)

        code_attr_body = (
            struct.pack(">HHI", max_stack, max_locals, len(code))
            + code
            + struct.pack(">H", len(exc_table))
            + bytes(exc_bytes)
            + struct.pack(">H", 0)  # code attributes count
        )
        code_attr = struct.pack(">HI", self.utf8("Code"), len(code_attr_body)) + code_attr_body
        self.methods.append(
            struct.pack(">HHHH", access, self.utf8(name), self.utf8(desc), 1) + code_attr
        )

    def add_default_ctor(self) -> None:
        code = bytearray()
        code += bytes([0x2A])  # aload_0
        code += b"\xB7" + struct.pack(">H", self.methodref(self.super_class, "<init>", "()V"))
        code += bytes([0xB1])  # return
        self.add_method(0x0001, "<init>", "()V", bytes(code), max_stack=1, max_locals=1)

    def add_runtime_annotation(self, type_desc: str, kv_pairs: dict[str, str]) -> None:
        attr_name = self.utf8("RuntimeVisibleAnnotations")
        body = bytearray()
        body += struct.pack(">HH", 1, self.utf8(type_desc))
        body += struct.pack(">H", len(kv_pairs))
        for k, v in kv_pairs.items():
            body += struct.pack(">HBH", self.utf8(k), ord("s"), self.utf8(v))
        self.class_attrs.append(struct.pack(">HI", attr_name, len(body)) + bytes(body))

    def build(self, access_flags: int = 0x0021) -> bytes:
        out = bytearray()
        out += b"\xCA\xFE\xBA\xBE"
        out += struct.pack(">HH", 0, 49)  # Java 5 (49.0)
        out += struct.pack(">H", len(self.cp))
        for entry in self.cp[1:]:
            out += entry
        out += struct.pack(">HHHH", access_flags, self.this_idx, self.super_idx, len(self.iface_idxs))
        for idx in self.iface_idxs:
            out += struct.pack(">H", idx)
        out += struct.pack(">H", len(self.fields))
        for f in self.fields:
            out += f
        out += struct.pack(">H", len(self.methods))
        for m in self.methods:
            out += m
        out += struct.pack(">H", len(self.class_attrs))
        for a in self.class_attrs:
            out += a
        return bytes(out)


class CodeAsm:
    """Tiny helper to emit JVM bytecode with symbolic labels."""

    def __init__(self, cb: ClassBuilder):
        self.cb = cb
        self.code = bytearray()
        self.labels: dict[str, int] = {}
        self.fixups: list[tuple[int, int, str]] = []  # (op_pos, operand_pos, label)

    def pos(self) -> int:
        return len(self.code)

    def label(self, name: str) -> None:
        self.labels[name] = len(self.code)

    def op(self, *b: int) -> None:
        self.code.extend(b)

    def ldc_str(self, s: str) -> None:
        idx = self.cb.string(s)
        if idx < 256:
            self.code.extend([0x12, idx])
        else:
            self.code.extend(b"\x13" + struct.pack(">H", idx))

    def ldc_int(self, val: int) -> None:
        idx = self.cb.int_const(val)
        if idx < 256:
            self.code.extend([0x12, idx])
        else:
            self.code.extend(b"\x13" + struct.pack(">H", idx))

    def ldc_long(self, val: int) -> None:
        idx = self.cb.long_const(val)
        self.code.extend(b"\x14" + struct.pack(">H", idx))

    def bipush(self, v: int) -> None:
        if -1 <= v <= 5:
            self.code.append(0x03 + v)
        elif -128 <= v <= 127:
            self.code.extend([0x10, v & 0xFF])
        else:
            self.code.extend(b"\x11" + struct.pack(">h", v))

    def getstatic(self, owner: str, name: str, desc: str) -> None:
        self.code.extend(b"\xB2" + struct.pack(">H", self.cb.fieldref(owner, name, desc)))

    def putstatic(self, owner: str, name: str, desc: str) -> None:
        self.code.extend(b"\xB3" + struct.pack(">H", self.cb.fieldref(owner, name, desc)))

    def invokevirtual(self, owner: str, name: str, desc: str) -> None:
        self.code.extend(b"\xB6" + struct.pack(">H", self.cb.methodref(owner, name, desc)))

    def invokespecial(self, owner: str, name: str, desc: str) -> None:
        self.code.extend(b"\xB7" + struct.pack(">H", self.cb.methodref(owner, name, desc)))

    def invokestatic(self, owner: str, name: str, desc: str) -> None:
        self.code.extend(b"\xB8" + struct.pack(">H", self.cb.methodref(owner, name, desc)))

    def invokeinterface(self, owner: str, name: str, desc: str, count: int) -> None:
        self.code.extend(b"\xB9" + struct.pack(">HBB", self.cb.imethodref(owner, name, desc), count, 0))

    def new_obj(self, owner: str) -> None:
        self.code.extend(b"\xBB" + struct.pack(">H", self.cb.cls(owner)))

    def anewarray(self, owner: str) -> None:
        self.code.extend(b"\xBD" + struct.pack(">H", self.cb.cls(owner)))

    def checkcast(self, owner: str) -> None:
        self.code.extend(b"\xC0" + struct.pack(">H", self.cb.cls(owner)))

    def jump(self, opcode: int, target: str) -> None:
        op_pos = len(self.code)
        self.code.append(opcode)
        operand_pos = len(self.code)
        self.code.extend(b"\x00\x00")
        self.fixups.append((op_pos, operand_pos, target))

    def finish(self) -> bytes:
        for op_pos, operand_pos, lbl in self.fixups:
            offset = self.labels[lbl] - op_pos
            struct.pack_into(">h", self.code, operand_pos, offset)
        return bytes(self.code)


def build_turbo_engine() -> bytes:
    ME = "com/obsidianclient/core/ObsidianTurboEngine"
    cb = ClassBuilder(ME)
    cb.add_field(0x004A, "initialized", "Z")       # private static volatile boolean
    cb.add_field(0x004A, "startTimeMs", "J")       # private static volatile long
    cb.add_field(0x004A, "vsyncForcedOff", "Z")    # private static volatile boolean
    cb.add_field(0x004A, "lastThreadsTuned", "I")  # private static volatile int
    cb.add_field(0x004A, "activeLoader", "Ljava/lang/String;")
    cb.add_default_ctor()

    # 1. private static void applyEarlyProperties()
    a = CodeAsm(cb)
    for k, v in [
        ("joml.fastmath", "true"),
        ("joml.sinLookup", "false"),
        ("io.netty.leakDetection.level", "DISABLED"),
        ("sun.java2d.noddraw", "true"),
        ("obsidian.core.active", "true"),
        ("sun.awt.noerasebackground", "true"),
        ("obsidian.low_latency", "true"),
        ("obsidian.shiftgui.active", "true"),
        ("org.lwjgl.util.NoChecks", "true"),
    ]:
        t_start = a.pos()
        a.ldc_str(k)
        a.ldc_str(v)
        a.invokestatic("java/lang/System", "setProperty", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;")
        a.op(0x57)  # pop
        t_end = a.pos()
        # wrap in no-op? System.setProperty won't fail for hardcoded non-null keys
        _ = (t_start, t_end)
    a.op(0xB1)  # return
    cb.add_method(0x000A, "applyEarlyProperties", "()V", a.finish(), max_stack=4, max_locals=1)

    # 2. private static boolean enforceGlfwSwapInterval()
    a = CodeAsm(cb)
    try_s = a.pos()
    a.ldc_str("org.lwjgl.glfw.GLFW")
    a.invokestatic("java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;")
    a.op(0x4B)  # astore_0 (Class<?> glfw)
    # check glfwGetCurrentContext() != 0L
    a.op(0x2A)  # aload_0
    a.ldc_str("glfwGetCurrentContext")
    a.bipush(0)
    a.anewarray("java/lang/Class")
    a.invokevirtual("java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;")
    a.op(0x01)  # aconst_null
    a.bipush(0)
    a.anewarray("java/lang/Object")
    a.invokevirtual("java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;")
    a.checkcast("java/lang/Long")
    a.invokevirtual("java/lang/Long", "longValue", "()J")
    a.op(0x09, 0x94)  # lconst_0, lcmp
    a.jump(0x99, "no_ctx")  # ifeq no_ctx
    # invoke glfwSwapInterval(0)
    a.op(0x2A)  # aload_0
    a.ldc_str("glfwSwapInterval")
    a.bipush(1)
    a.anewarray("java/lang/Class")
    a.op(0x59, 0x03)  # dup, iconst_0
    a.getstatic("java/lang/Integer", "TYPE", "Ljava/lang/Class;")
    a.op(0x53)  # aastore
    a.invokevirtual("java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;")
    a.op(0x01)  # aconst_null
    a.bipush(1)
    a.anewarray("java/lang/Object")
    a.op(0x59, 0x03, 0x03)  # dup, iconst_0, iconst_0
    a.invokestatic("java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;")
    a.op(0x53)  # aastore
    a.invokevirtual("java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;")
    a.op(0x57)  # pop
    a.bipush(1)
    a.op(0xAC)  # ireturn
    a.label("no_ctx")
    a.bipush(0)
    a.op(0xAC)
    try_e = a.pos()
    catch_p = a.pos()
    a.op(0x57)  # pop Throwable
    a.bipush(0)
    a.op(0xAC)
    cb.add_method(
        0x000A,
        "enforceGlfwSwapInterval",
        "()Z",
        a.finish(),
        max_stack=6,
        max_locals=2,
        exc_table=[(try_s, try_e, catch_p, "java/lang/Throwable")],
    )

    # 3. public static int tuneAllThreads()
    # local 0: ThreadGroup g
    # local 1: ThreadGroup parent
    # local 2: Thread[] arr
    # local 3: int count
    # local 4: int tuned
    # local 5: int i
    # local 6: Thread t
    # local 7: String name
    a = CodeAsm(cb)
    try_s = a.pos()
    a.invokestatic("java/lang/Thread", "currentThread", "()Ljava/lang/Thread;")
    a.invokevirtual("java/lang/Thread", "getThreadGroup", "()Ljava/lang/ThreadGroup;")
    a.op(0x4B)  # astore_0
    a.label("root_loop")
    a.op(0x2A)  # aload_0
    a.invokevirtual("java/lang/ThreadGroup", "getParent", "()Ljava/lang/ThreadGroup;")
    a.op(0x59, 0x4C)  # dup, astore_1
    a.jump(0xC6, "root_done")  # ifnull
    a.op(0x2B, 0x4B)  # aload_1, astore_0
    a.jump(0xA7, "root_loop")  # goto
    a.label("root_done")
    a.op(0x2A)  # aload_0
    a.invokevirtual("java/lang/ThreadGroup", "activeCount", "()I")
    a.bipush(16)
    a.op(0x60)  # iadd
    a.anewarray("java/lang/Thread")
    a.op(0x4D)  # astore_2
    a.op(0x2A, 0x2C, 0x04)  # aload_0, aload_2, iconst_1
    a.invokevirtual("java/lang/ThreadGroup", "enumerate", "([Ljava/lang/Thread;Z)I")
    a.op(0x3E)  # istore_3 (count)
    a.bipush(0)
    a.op(0x36, 4)  # istore 4 (tuned)
    a.bipush(0)
    a.op(0x36, 5)  # istore 5 (i)

    a.label("for_cond")
    a.op(0x15, 5, 0x1D)  # iload 5, iload_3
    a.jump(0xA2, "for_end")  # if_icmpge
    a.op(0x2C, 0x15, 5, 0x32)  # aload_2, iload 5, aaload
    a.op(0x59, 0x3A, 6)  # dup, astore 6 (t)
    a.jump(0xC6, "next_iter")  # ifnull
    a.op(0x19, 6)  # aload 6
    a.invokevirtual("java/lang/Thread", "getName", "()Ljava/lang/String;")
    a.op(0x59, 0x3A, 7)  # dup, astore 7 (name)
    a.jump(0xC6, "next_iter")

    # Check Render / Client thread -> 10
    a.op(0x19, 7)
    a.ldc_str("Render thread")
    a.invokevirtual("java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z")
    a.jump(0x9A, "set_max")
    a.op(0x19, 7)
    a.ldc_str("Client thread")
    a.invokevirtual("java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z")
    a.jump(0x99, "chk_server")
    a.label("set_max")
    a.op(0x19, 6)
    a.bipush(10)
    a.invokevirtual("java/lang/Thread", "setPriority", "(I)V")
    a.op(0x84, 4, 1)  # iinc 4, 1
    a.jump(0xA7, "next_iter")

    # Check Server thread -> 8
    a.label("chk_server")
    a.op(0x19, 7)
    a.ldc_str("Server thread")
    a.invokevirtual("java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z")
    a.jump(0x99, "chk_netty")
    a.op(0x19, 6)
    a.bipush(8)
    a.invokevirtual("java/lang/Thread", "setPriority", "(I)V")
    a.op(0x84, 4, 1)
    a.jump(0xA7, "next_iter")

    # Check Netty -> 7
    a.label("chk_netty")
    a.op(0x19, 7)
    a.ldc_str("Netty")
    a.invokevirtual("java/lang/String", "startsWith", "(Ljava/lang/String;)Z")
    a.jump(0x99, "chk_worker")
    a.op(0x19, 6)
    a.bipush(7)
    a.invokevirtual("java/lang/Thread", "setPriority", "(I)V")
    a.op(0x84, 4, 1)
    a.jump(0xA7, "next_iter")

    # Check Worker-Main / IO-Worker / Chunk -> 3
    a.label("chk_worker")
    a.op(0x19, 7)
    a.ldc_str("Worker-Main")
    a.invokevirtual("java/lang/String", "startsWith", "(Ljava/lang/String;)Z")
    a.jump(0x9A, "set_low")
    a.op(0x19, 7)
    a.ldc_str("IO-Worker")
    a.invokevirtual("java/lang/String", "startsWith", "(Ljava/lang/String;)Z")
    a.jump(0x9A, "set_low")
    a.op(0x19, 7)
    a.ldc_str("Chunk")
    a.invokevirtual("java/lang/String", "startsWith", "(Ljava/lang/String;)Z")
    a.jump(0x99, "next_iter")
    a.label("set_low")
    a.op(0x19, 6)
    a.bipush(3)
    a.invokevirtual("java/lang/Thread", "setPriority", "(I)V")
    a.op(0x84, 4, 1)

    a.label("next_iter")
    a.op(0x84, 5, 1)  # iinc 5, 1
    a.jump(0xA7, "for_cond")

    a.label("for_end")
    a.op(0x15, 4)  # iload 4
    a.putstatic(ME, "lastThreadsTuned", "I")
    a.op(0x15, 4, 0xAC)  # iload 4, ireturn
    try_e = a.pos()
    catch_p = a.pos()
    a.op(0x57)
    a.bipush(0)
    a.op(0xAC)
    cb.add_method(
        0x0009,
        "tuneAllThreads",
        "()I",
        a.finish(),
        max_stack=4,
        max_locals=8,
        exc_table=[(try_s, try_e, catch_p, "java/lang/Throwable")],
    )

    # 4. public static void writeTelemetry(String status)
    # local 0: status
    # local 1: Runtime rt
    # local 2-3: long heapUsed
    # local 4-5: long heapMax
    # local 6-7: long uptimeSec
    # local 8: StringBuilder sb
    # local 9: FileOutputStream fos
    a = CodeAsm(cb)
    try_s = a.pos()
    a.invokestatic("java/lang/Runtime", "getRuntime", "()Ljava/lang/Runtime;")
    a.op(0x4C)  # astore_1
    a.op(0x2B)
    a.invokevirtual("java/lang/Runtime", "totalMemory", "()J")
    a.op(0x2B)
    a.invokevirtual("java/lang/Runtime", "freeMemory", "()J")
    a.op(0x65)  # lsub
    a.ldc_long(1048576)
    a.op(0x6D)  # ldiv
    a.op(0x37, 2)  # lstore_2
    a.op(0x2B)
    a.invokevirtual("java/lang/Runtime", "maxMemory", "()J")
    a.ldc_long(1048576)
    a.op(0x6D)
    a.op(0x37, 4)  # lstore 4
    a.invokestatic("java/lang/System", "currentTimeMillis", "()J")
    a.getstatic(ME, "startTimeMs", "J")
    a.op(0x65)
    a.ldc_long(1000)
    a.op(0x6D)
    a.op(0x37, 6)  # lstore 6

    a.new_obj("java/lang/StringBuilder")
    a.op(0x59)
    a.invokespecial("java/lang/StringBuilder", "<init>", "()V")
    a.op(0x3A, 8)  # astore 8

    def sb_str(s: str) -> None:
        a.op(0x19, 8)
        a.ldc_str(s)
        a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
        a.op(0x57)

    sb_str('{"client":"ObsidianClient","version":"2.4.0","status":"')
    a.op(0x19, 8)
    a.op(0x2A)  # aload_0 (status)
    a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
    a.op(0x57)

    sb_str('","mc_version":"')
    a.op(0x19, 8)
    a.ldc_str("obsidian.mc_version")
    a.ldc_str("1.20+")
    a.invokestatic("java/lang/System", "getProperty", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;")
    a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
    a.op(0x57)

    sb_str('","loader":"')
    a.op(0x19, 8)
    a.getstatic(ME, "activeLoader", "Ljava/lang/String;")
    a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
    a.op(0x57)

    sb_str('","heap_used_mb":')
    a.op(0x19, 8)
    a.op(0x16, 2)  # lload_2
    a.invokevirtual("java/lang/StringBuilder", "append", "(J)Ljava/lang/StringBuilder;")
    a.op(0x57)

    sb_str(',"heap_max_mb":')
    a.op(0x19, 8)
    a.op(0x16, 4)  # lload 4
    a.invokevirtual("java/lang/StringBuilder", "append", "(J)Ljava/lang/StringBuilder;")
    a.op(0x57)

    sb_str(',"threads_tuned":')
    a.op(0x19, 8)
    a.getstatic(ME, "lastThreadsTuned", "I")
    a.invokevirtual("java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;")
    a.op(0x57)

    sb_str(',"vsync_forced_off":')
    a.op(0x19, 8)
    a.getstatic(ME, "vsyncForcedOff", "Z")
    a.invokevirtual("java/lang/StringBuilder", "append", "(Z)Ljava/lang/StringBuilder;")
    a.op(0x57)

    sb_str(',"joml_fastmath":true,"uptime_sec":')
    a.op(0x19, 8)
    a.op(0x16, 6)  # lload 6
    a.invokevirtual("java/lang/StringBuilder", "append", "(J)Ljava/lang/StringBuilder;")
    a.op(0x57)

    sb_str(',"updated_at_ms":')
    a.op(0x19, 8)
    a.invokestatic("java/lang/System", "currentTimeMillis", "()J")
    a.invokevirtual("java/lang/StringBuilder", "append", "(J)Ljava/lang/StringBuilder;")
    a.op(0x57)

    sb_str("}\n")

    # Write to <obsidian.game_dir>/obsidian-telemetry.json
    a.new_obj("java/io/FileOutputStream")
    a.op(0x59)
    a.new_obj("java/io/File")
    a.op(0x59)
    a.ldc_str("obsidian.game_dir")
    a.ldc_str(".")
    a.invokestatic("java/lang/System", "getProperty", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;")
    a.ldc_str("obsidian-telemetry.json")
    a.invokespecial("java/io/File", "<init>", "(Ljava/lang/String;Ljava/lang/String;)V")
    a.invokespecial("java/io/FileOutputStream", "<init>", "(Ljava/io/File;)V")
    a.op(0x3A, 9)  # astore 9
    a.op(0x19, 9)
    a.op(0x19, 8)
    a.invokevirtual("java/lang/StringBuilder", "toString", "()Ljava/lang/String;")
    a.ldc_str("UTF-8")
    a.invokevirtual("java/lang/String", "getBytes", "(Ljava/lang/String;)[B")
    a.invokevirtual("java/io/FileOutputStream", "write", "([B)V")
    a.op(0x19, 9)
    a.invokevirtual("java/io/FileOutputStream", "close", "()V")
    a.op(0xB1)
    try_e = a.pos()
    catch_p = a.pos()
    a.op(0x57, 0xB1)
    cb.add_method(
        0x0009,
        "writeTelemetry",
        "(Ljava/lang/String;)V",
        a.finish(),
        max_stack=6,
        max_locals=10,
        exc_table=[(try_s, try_e, catch_p, "java/lang/Throwable")],
    )

    # 5. public static synchronized void init(String loader)
    a = CodeAsm(cb)
    a.op(0x2A)  # aload_0
    a.jump(0xC7, "loader_ok")  # ifnonnull
    a.ldc_str("unknown")
    a.op(0x4B)  # astore_0
    a.label("loader_ok")
    a.op(0x2A)
    a.putstatic(ME, "activeLoader", "Ljava/lang/String;")
    a.invokestatic(ME, "applyEarlyProperties", "()V")
    # Boost current thread
    a.invokestatic("java/lang/Thread", "currentThread", "()Ljava/lang/Thread;")
    a.bipush(10)
    a.invokevirtual("java/lang/Thread", "setPriority", "(I)V")
    # Idempotent one-time governor + banner + shutdown hook
    a.getstatic(ME, "initialized", "Z")
    a.jump(0x9A, "already_init")
    a.bipush(1)
    a.putstatic(ME, "initialized", "Z")
    a.invokestatic("java/lang/System", "currentTimeMillis", "()J")
    a.putstatic(ME, "startTimeMs", "J")

    # Print banner
    a.getstatic("java/lang/System", "out", "Ljava/io/PrintStream;")
    a.new_obj("java/lang/StringBuilder")
    a.op(0x59)
    a.invokespecial("java/lang/StringBuilder", "<init>", "()V")
    a.ldc_str("[ObsidianClient] Ready (")
    a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
    a.op(0x2A)
    a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
    a.ldc_str(") | MC ")
    a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
    a.ldc_str("obsidian.mc_version")
    a.ldc_str("1.20+")
    a.invokestatic("java/lang/System", "getProperty", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;")
    a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
    a.ldc_str("")
    a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
    a.invokevirtual("java/lang/StringBuilder", "toString", "()Ljava/lang/String;")
    a.invokevirtual("java/io/PrintStream", "println", "(Ljava/lang/String;)V")

    a.invokestatic("com/obsidianclient/core/ObsidianShiftRuntime", "init", "()V")
    a.invokestatic(ME, "tuneAllThreads", "()I")
    a.op(0x57)
    a.ldc_str("running")
    a.invokestatic(ME, "writeTelemetry", "(Ljava/lang/String;)V")

    # Start Obsidian-Governor daemon thread
    a.new_obj("java/lang/Thread")
    a.op(0x59)
    a.new_obj("com/obsidianclient/core/ObsidianGovernor")
    a.op(0x59)
    a.invokespecial("com/obsidianclient/core/ObsidianGovernor", "<init>", "()V")
    a.ldc_str("Obsidian-Governor")
    a.invokespecial("java/lang/Thread", "<init>", "(Ljava/lang/Runnable;Ljava/lang/String;)V")
    a.op(0x4C)  # astore_1
    a.op(0x2B)
    a.bipush(1)
    a.invokevirtual("java/lang/Thread", "setDaemon", "(Z)V")
    a.op(0x2B)
    a.bipush(1)
    a.invokevirtual("java/lang/Thread", "setPriority", "(I)V")
    a.op(0x2B)
    a.invokevirtual("java/lang/Thread", "start", "()V")

    # Register shutdown hook
    a.invokestatic("java/lang/Runtime", "getRuntime", "()Ljava/lang/Runtime;")
    a.new_obj("java/lang/Thread")
    a.op(0x59)
    a.new_obj("com/obsidianclient/core/ObsidianShutdownHook")
    a.op(0x59)
    a.invokespecial("com/obsidianclient/core/ObsidianShutdownHook", "<init>", "()V")
    a.ldc_str("Obsidian-Shutdown")
    a.invokespecial("java/lang/Thread", "<init>", "(Ljava/lang/Runnable;Ljava/lang/String;)V")
    a.invokevirtual("java/lang/Runtime", "addShutdownHook", "(Ljava/lang/Thread;)V")

    a.label("already_init")
    a.op(0xB1)
    cb.add_method(0x0029, "init", "(Ljava/lang/String;)V", a.finish(), max_stack=6, max_locals=2)

    # 6. public static void premain(String args, Instrumentation inst)
    a = CodeAsm(cb)
    try_s = a.pos()
    a.op(0x2B)  # aload_1
    a.jump(0xC6, "no_inst")
    a.op(0x2B)
    a.new_obj("com/obsidianclient/core/ObsidianShiftTransformer")
    a.op(0x59)
    a.invokespecial("com/obsidianclient/core/ObsidianShiftTransformer", "<init>", "()V")
    a.invokeinterface("java/lang/instrument/Instrumentation", "addTransformer", "(Ljava/lang/instrument/ClassFileTransformer;)V", 2)
    a.label("no_inst")
    try_e = a.pos()
    a.ldc_str("javaagent")
    a.invokestatic(ME, "init", "(Ljava/lang/String;)V")
    a.op(0xB1)
    catch_p = a.pos()
    a.op(0x57, 0xB1)
    cb.add_method(
        0x0009,
        "premain",
        "(Ljava/lang/String;Ljava/lang/instrument/Instrumentation;)V",
        a.finish(),
        max_stack=4,
        max_locals=2,
        exc_table=[(try_s, try_e, catch_p, "java/lang/Throwable")],
    )

    # 7. public static void main(String[] args)
    a = CodeAsm(cb)
    a.ldc_str("selftest")
    a.invokestatic(ME, "init", "(Ljava/lang/String;)V")
    a.op(0xB1)
    cb.add_method(0x0009, "main", "([Ljava/lang/String;)V", a.finish(), max_stack=2, max_locals=1)

    return cb.build()




def build_glfw_transformer() -> bytes:
    """Pure-bytecode ClassFileTransformer that forces GLFW.glfwSwapInterval(0) everywhere."""
    ME = "com/obsidianclient/core/GlfwVsyncTransformer"
    cb = ClassBuilder(ME, interfaces=["java/lang/instrument/ClassFileTransformer"])
    cb.add_default_ctor()

    # private static int u2(byte[] b, int p)
    a = CodeAsm(cb)
    a.op(0x2A, 0x1B, 0x33)  # aload_0, iload_1, baload
    a.bipush(255)
    a.op(0x7E)  # iand
    a.bipush(8)
    a.op(0x78)  # ishl
    a.op(0x2A, 0x1B, 0x04, 0x60, 0x33)  # aload_0, iload_1, iconst_1, iadd, baload
    a.bipush(255)
    a.op(0x7E)  # iand
    a.op(0x80)  # ior
    a.op(0xAC)  # ireturn
    cb.add_method(0x000A, "u2", "([BI)I", a.finish(), max_stack=4, max_locals=2)

    # private static int u4(byte[] b, int p)
    a = CodeAsm(cb)
    a.op(0x2A, 0x1B)
    a.invokestatic(ME, "u2", "([BI)I")
    a.bipush(16)
    a.op(0x78)
    a.op(0x2A, 0x1B, 0x05, 0x60)  # aload_0, iload_1, iconst_2, iadd
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x80, 0xAC)
    cb.add_method(0x000A, "u4", "([BI)I", a.finish(), max_stack=4, max_locals=2)

    # public byte[] transform(ClassLoader l, String name, Class c, ProtectionDomain pd, byte[] buf)
    a = CodeAsm(cb)
    try_s = a.pos()
    a.op(0x2C)  # aload_2 (name)
    a.jump(0xC6, "ret_null")
    a.ldc_str("org/lwjgl/glfw/GLFW")
    a.op(0x2C)
    a.invokevirtual("java/lang/String", "equals", "(Ljava/lang/Object;)Z")
    a.jump(0x99, "ret_null")
    a.op(0x19, 5)  # aload 5 (buf)
    a.jump(0xC6, "ret_null")

    a.op(0x19, 5)
    a.bipush(8)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 7)  # cpCount
    a.bipush(10)
    a.op(0x36, 6)  # pos
    a.op(0x15, 7)
    a.anewarray("java/lang/String")
    a.op(0x3A, 8)  # utf8s

    a.bipush(1)
    a.op(0x36, 9)  # i
    a.label("cp_loop")
    a.op(0x15, 9, 0x15, 7)
    a.jump(0xA2, "cp_done")
    a.op(0x19, 5, 0x15, 6, 0x33)
    a.bipush(255)
    a.op(0x7E, 0x36, 10)  # tag
    a.op(0x84, 6, 1)

    a.op(0x15, 10, 0x04)
    a.jump(0xA0, "chk_w4")
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 11)  # len
    a.op(0x84, 6, 2)
    a.op(0x19, 8, 0x15, 9)
    a.new_obj("java/lang/String")
    a.op(0x59, 0x19, 5, 0x15, 6, 0x15, 11)
    a.ldc_str("UTF-8")
    a.invokespecial("java/lang/String", "<init>", "([BIILjava/lang/String;)V")
    a.op(0x53)
    a.op(0x15, 6, 0x15, 11, 0x60, 0x36, 6)
    a.jump(0xA7, "cp_next")

    a.label("chk_w4")
    for t in (3, 4, 9, 10, 11, 12, 17, 18):
        a.op(0x15, 10)
        a.bipush(t)
        a.jump(0x9F, "add4")
    a.op(0x15, 10)
    a.bipush(5)
    a.jump(0x9F, "add8")
    a.op(0x15, 10)
    a.bipush(6)
    a.jump(0x9F, "add8")
    for t in (7, 8, 16, 19, 20):
        a.op(0x15, 10)
        a.bipush(t)
        a.jump(0x9F, "add2")
    a.op(0x15, 10)
    a.bipush(15)
    a.jump(0x9F, "add3")
    a.jump(0xA7, "ret_null")

    a.label("add4")
    a.op(0x84, 6, 4)
    a.jump(0xA7, "cp_next")
    a.label("add8")
    a.op(0x84, 6, 8)
    a.op(0x84, 9, 1)
    a.jump(0xA7, "cp_next")
    a.label("add2")
    a.op(0x84, 6, 2)
    a.jump(0xA7, "cp_next")
    a.label("add3")
    a.op(0x84, 6, 3)

    a.label("cp_next")
    a.op(0x84, 9, 1)
    a.jump(0xA7, "cp_loop")

    a.label("cp_done")
    a.op(0x84, 6, 6)
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.bipush(2)
    a.op(0x68, 0x15, 6, 0x60, 0x05, 0x60, 0x36, 6)

    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 9)
    a.op(0x84, 6, 2)
    a.label("fld_loop")
    a.op(0x15, 9)
    a.jump(0x9E, "fld_done")
    a.op(0x84, 6, 6)
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 10)
    a.op(0x84, 6, 2)
    a.label("fattr_loop")
    a.op(0x15, 10)
    a.jump(0x9E, "fattr_done")
    a.op(0x84, 6, 2)
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u4", "([BI)I")
    a.op(0x15, 6, 0x60, 0x07, 0x60, 0x36, 6)
    a.op(0x84, 10, 0xFF)
    a.jump(0xA7, "fattr_loop")
    a.label("fattr_done")
    a.op(0x84, 9, 0xFF)
    a.jump(0xA7, "fld_loop")

    a.label("fld_done")
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 9)
    a.op(0x84, 6, 2)

    a.label("mth_loop")
    a.op(0x15, 9)
    a.jump(0x9E, "ret_null")
    a.op(0x84, 6, 2)
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 12)
    a.op(0x84, 6, 2)
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 13)
    a.op(0x84, 6, 2)
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 10)
    a.op(0x84, 6, 2)

    a.bipush(0)
    a.op(0x36, 11)
    a.ldc_str("glfwSwapInterval")
    a.op(0x19, 8, 0x15, 12, 0x32)
    a.invokevirtual("java/lang/String", "equals", "(Ljava/lang/Object;)Z")
    a.jump(0x99, "mattr_loop")
    a.ldc_str("(I)V")
    a.op(0x19, 8, 0x15, 13, 0x32)
    a.invokevirtual("java/lang/String", "equals", "(Ljava/lang/Object;)Z")
    a.jump(0x99, "mattr_loop")
    a.bipush(1)
    a.op(0x36, 11)

    a.label("mattr_loop")
    a.op(0x15, 10)
    a.jump(0x9E, "mattr_done")
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 12)
    a.op(0x84, 6, 2)
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u4", "([BI)I")
    a.op(0x36, 13)
    a.op(0x84, 6, 4)

    a.op(0x15, 11)
    a.jump(0x99, "skip_mattr")
    a.ldc_str("Code")
    a.op(0x19, 8, 0x15, 12, 0x32)
    a.invokevirtual("java/lang/String", "equals", "(Ljava/lang/Object;)Z")
    a.jump(0x99, "skip_mattr")

    # Scan first min(codeLen, 20) bytes of glfwSwapInterval(I)V for iload_0 (0x1A), skipping 2-byte operands of getstatic/invokestatic
    # Reuse local 11 (isTarget no longer needed) as scan offset k = 0; local 12 = codeStart (pos + 8); local 13 = scanLimit
    a.op(0x15, 6, 0x10, 8, 0x60, 0x36, 12)  # codeStart = pos + 8
    a.op(0x19, 5, 0x15, 6, 0x07, 0x60)  # pos + 4 (codeLength)
    a.invokestatic(ME, "u4", "([BI)I")
    a.op(0x36, 13)  # codeLen
    a.op(0x15, 13)
    a.bipush(20)
    a.jump(0xA4, "len_ok")  # if_icmple
    a.bipush(20)
    a.op(0x36, 13)
    a.label("len_ok")
    a.bipush(0)
    a.op(0x36, 11)  # k = 0
    a.label("scan_loop")
    a.op(0x15, 11, 0x15, 13)
    a.jump(0xA2, "ret_null")  # k >= scanLimit
    a.op(0x15, 12, 0x15, 11, 0x60)  # stack: idx = codeStart + k
    a.op(0x19, 5, 0x5F, 0x33)  # swap -> buf, idx -> baload -> op
    a.op(0x59)
    a.bipush(0x1A)
    a.jump(0x9F, "found_iload0")
    # if op == 0xB2 (getstatic) or op == 0xB8 (invokestatic), k += 2
    a.op(0x59)
    a.bipush(-78)  # (byte)0xB2 = -78
    a.jump(0x9F, "skip2")
    a.bipush(-72)  # (byte)0xB8 = -72
    a.jump(0x9F, "skip2_nopop")
    a.jump(0xA7, "scan_next")
    a.label("skip2")
    a.op(0x57)  # pop op
    a.label("skip2_nopop")
    a.op(0x84, 11, 2)
    a.label("scan_next")
    a.op(0x84, 11, 1)
    a.jump(0xA7, "scan_loop")

    a.label("found_iload0")
    a.op(0x57)  # pop op
    a.op(0x19, 5)
    a.invokevirtual("[B", "clone", "()Ljava/lang/Object;")
    a.checkcast("[B")
    a.op(0x3A, 14)
    a.op(0x19, 14, 0x15, 12, 0x15, 11, 0x60, 0x06, 0x54)  # out[codeStart + k] = 3 (iconst_0)
    a.op(0x19, 14, 0xB0)

    a.label("skip_mattr")
    a.op(0x15, 6, 0x15, 13, 0x60, 0x36, 6)
    a.op(0x84, 10, 0xFF)
    a.jump(0xA7, "mattr_loop")

    a.label("mattr_done")
    a.op(0x84, 9, 0xFF)
    a.jump(0xA7, "mth_loop")

    a.label("ret_null")
    a.op(0x01, 0xB0)
    try_e = a.pos()
    catch_p = a.pos()
    a.op(0x57, 0x01, 0xB0)

    cb.add_method(
        0x0001,
        "transform",
        "(Ljava/lang/ClassLoader;Ljava/lang/String;Ljava/lang/Class;Ljava/security/ProtectionDomain;[B)[B",
        a.finish(),
        max_stack=8,
        max_locals=15,
        exc_table=[(try_s, try_e, catch_p, "java/lang/Throwable")],
    )
    return cb.build()




def build_shift_transformer() -> bytes:
    """Pure-bytecode ClassFileTransformer that hooks GLFW.glfwSwapBuffers(J)V -> ObsidianShiftRuntime.onFrameSwap(J)V.
    Handles Java 8-25 StackMapTable & LineNumberTable offsets cleanly so strict JVM verification passes 100%.
    """
    ME = "com/obsidianclient/core/ObsidianShiftTransformer"
    cb = ClassBuilder(ME, interfaces=["java/lang/instrument/ClassFileTransformer"])
    cb.add_default_ctor()

    # private static int u2(byte[] b, int p)
    a = CodeAsm(cb)
    a.op(0x2A, 0x1B, 0x33)
    a.bipush(255)
    a.op(0x7E)
    a.bipush(8)
    a.op(0x78)
    a.op(0x2A, 0x1B, 0x04, 0x60, 0x33)
    a.bipush(255)
    a.op(0x7E, 0x80, 0xAC)
    cb.add_method(0x000A, "u2", "([BI)I", a.finish(), max_stack=4, max_locals=2)

    # private static int u4(byte[] b, int p)
    a = CodeAsm(cb)
    a.op(0x2A, 0x1B)
    a.invokestatic(ME, "u2", "([BI)I")
    a.bipush(16)
    a.op(0x78)
    a.op(0x2A, 0x1B, 0x05, 0x60)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x80, 0xAC)
    cb.add_method(0x000A, "u4", "([BI)I", a.finish(), max_stack=4, max_locals=2)

    # private static void putU2(byte[] b, int p, int v)
    a = CodeAsm(cb)
    a.op(0x2A, 0x1B, 0x1C, 0x10, 8, 0x7A, 0x91, 0x54)
    a.op(0x2A, 0x1B, 0x04, 0x60, 0x1C, 0x91, 0x54)
    a.op(0xB1)
    cb.add_method(0x000A, "putU2", "([BII)V", a.finish(), max_stack=4, max_locals=3)

    # private static void writeUtf8Cp(ByteArrayOutputStream out, String s)
    a = CodeAsm(cb)
    a.op(0x2B)
    a.ldc_str("UTF-8")
    a.invokevirtual("java/lang/String", "getBytes", "(Ljava/lang/String;)[B")
    a.op(0x4D)
    a.op(0x2A, 0x04)
    a.invokevirtual("java/io/ByteArrayOutputStream", "write", "(I)V")
    a.op(0x2A, 0x2C, 0xBE, 0x10, 8, 0x7A, 0x11, 0, 255, 0x7E)
    a.invokevirtual("java/io/ByteArrayOutputStream", "write", "(I)V")
    a.op(0x2A, 0x2C, 0xBE, 0x11, 0, 255, 0x7E)
    a.invokevirtual("java/io/ByteArrayOutputStream", "write", "(I)V")
    a.op(0x2A, 0x2C, 0x03, 0x2C, 0xBE)
    a.invokevirtual("java/io/ByteArrayOutputStream", "write", "([BII)V")
    a.op(0xB1)
    cb.add_method(0x000A, "writeUtf8Cp", "(Ljava/io/ByteArrayOutputStream;Ljava/lang/String;)V", a.finish(), max_stack=5, max_locals=3)

    # private static void writeU2(ByteArrayOutputStream out, int v)
    a = CodeAsm(cb)
    a.op(0x2A, 0x1B, 0x10, 8, 0x7A, 0x11, 0, 255, 0x7E)
    a.invokevirtual("java/io/ByteArrayOutputStream", "write", "(I)V")
    a.op(0x2A, 0x1B, 0x11, 0, 255, 0x7E)
    a.invokevirtual("java/io/ByteArrayOutputStream", "write", "(I)V")
    a.op(0xB1)
    cb.add_method(0x000A, "writeU2", "(Ljava/io/ByteArrayOutputStream;I)V", a.finish(), max_stack=3, max_locals=2)

    # private static void writeU4(ByteArrayOutputStream out, int v)
    a = CodeAsm(cb)
    a.op(0x2A, 0x1B, 0x10, 16, 0x7A)
    a.invokestatic(ME, "writeU2", "(Ljava/io/ByteArrayOutputStream;I)V")
    a.op(0x2A, 0x1B)
    a.invokestatic(ME, "writeU2", "(Ljava/io/ByteArrayOutputStream;I)V")
    a.op(0xB1)
    cb.add_method(0x000A, "writeU4", "(Ljava/io/ByteArrayOutputStream;I)V", a.finish(), max_stack=3, max_locals=2)

    # private static void patchCodeTail(byte[] out, int tailStart, String[] utf8s)
    # Patches exception_table (+4), StackMapTable first frame (+4), and LineNumberTable (+4) in place on out[]
    a = CodeAsm(cb)
    try_s = a.pos()
    # local 0=out, 1=p, 2=utf8s, 3=cnt, 4=i, 5=nameIdx, 6=alen, 7=ft
    a.op(0x2A, 0x1B)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x3E)  # istore_3 (excCount)
    a.op(0x84, 1, 2)
    a.label("exc_lp")
    a.op(0x1D)
    a.jump(0x9E, "exc_done")
    # start_pc, end_pc, handler_pc each +4
    for off in (0, 2, 4):
        a.op(0x2A, 0x1B)
        if off:
            a.bipush(off)
            a.op(0x60)
        a.op(0x59)  # dup idx
        a.op(0x2A, 0x5F)
        a.invokestatic(ME, "u2", "([BI)I")
        a.bipush(4)
        a.op(0x60)
        a.invokestatic(ME, "putU2", "([BII)V")
    a.op(0x84, 1, 8)
    a.op(0x84, 3, 0xFF)
    a.jump(0xA7, "exc_lp")

    a.label("exc_done")
    # code sub-attributes count
    a.op(0x2A, 0x1B)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x3E)  # istore_3 (subAttrCount)
    a.op(0x84, 1, 2)
    a.label("sub_lp")
    a.op(0x1D)
    a.jump(0x9E, "sub_done")
    a.op(0x2A, 0x1B)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 5)  # nameIdx
    a.op(0x84, 1, 2)
    a.op(0x2A, 0x1B)
    a.invokestatic(ME, "u4", "([BI)I")
    a.op(0x36, 6)  # alen
    a.op(0x84, 1, 4)

    # Check if StackMapTable
    a.ldc_str("StackMapTable")
    a.op(0x2C, 0x15, 5, 0x32)
    a.invokevirtual("java/lang/String", "equals", "(Ljava/lang/Object;)Z")
    a.jump(0x99, "chk_lnt")
    # Patch first frame in StackMapTable at p+2 (p..p+1 is number_of_entries)
    a.op(0x2A, 0x1B)
    a.invokestatic(ME, "u2", "([BI)I")
    a.jump(0x9E, "sub_next")  # if entries <= 0
    a.op(0x2A, 0x1B, 0x05, 0x60, 0x33)  # out[p+2]
    a.bipush(255)
    a.op(0x7E, 0x36, 7)  # ft = unsigned byte
    # Case 1: ft <= 59 (same_frame) -> out[p+2] = ft + 4
    a.op(0x15, 7)
    a.bipush(59)
    a.jump(0xA3, "smt_c2")
    a.op(0x2A, 0x1B, 0x05, 0x60, 0x15, 7, 0x07, 0x60, 0x91, 0x54)
    a.jump(0xA7, "sub_next")
    # Case 2: 64 <= ft <= 123 (same_locals_1_stack_item_frame) -> out[p+2] = ft + 4
    a.label("smt_c2")
    a.op(0x15, 7)
    a.bipush(64)
    a.jump(0xA1, "smt_c3")
    a.op(0x15, 7)
    a.bipush(123)
    a.jump(0xA3, "smt_c3")
    a.op(0x2A, 0x1B, 0x05, 0x60, 0x15, 7, 0x07, 0x60, 0x91, 0x54)
    a.jump(0xA7, "sub_next")
    # Case 3: ft >= 247 (extended/chop/append/full frame: u2 offset_delta at p+3) -> +4
    a.label("smt_c3")
    a.op(0x15, 7)
    a.bipush(247)
    a.jump(0xA1, "sub_next")
    a.op(0x2A, 0x1B, 0x06, 0x60)  # p+3
    a.op(0x2A, 0x1B, 0x06, 0x60)
    a.invokestatic(ME, "u2", "([BI)I")
    a.bipush(4)
    a.op(0x60)
    a.invokestatic(ME, "putU2", "([BII)V")
    a.jump(0xA7, "sub_next")

    # Check if LineNumberTable
    a.label("chk_lnt")
    a.ldc_str("LineNumberTable")
    a.op(0x2C, 0x15, 5, 0x32)
    a.invokevirtual("java/lang/String", "equals", "(Ljava/lang/Object;)Z")
    a.jump(0x99, "sub_next")
    a.op(0x2A, 0x1B)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 4)  # lntCount
    a.bipush(0)
    a.op(0x36, 7)  # k = 0
    a.label("lnt_lp")
    a.op(0x15, 7, 0x15, 4)
    a.jump(0xA2, "sub_next")
    # offset = p + 2 + k*4
    a.op(0x1B, 0x05, 0x60, 0x15, 7, 0x07, 0x68, 0x60)
    a.op(0x59)  # dup off
    a.op(0x2A, 0x5F)  # out, off
    a.invokestatic(ME, "u2", "([BI)I")
    a.bipush(4)
    a.op(0x60)
    a.op(0x2A, 0x5F)  # wait: need (out, off, val)
    # Clean stack: recompute
    a.code = a.code[:-2]  # undo last 2 bytes
    a.op(0x57, 0x57)  # pop val, off
    a.op(0x2A)  # out
    a.op(0x1B, 0x05, 0x60, 0x15, 7, 0x07, 0x68, 0x60)  # off
    a.op(0x2A, 0x1B, 0x05, 0x60, 0x15, 7, 0x07, 0x68, 0x60)
    a.invokestatic(ME, "u2", "([BI)I")
    a.bipush(4)
    a.op(0x60)
    a.invokestatic(ME, "putU2", "([BII)V")
    a.op(0x84, 7, 1)
    a.jump(0xA7, "lnt_lp")

    a.label("sub_next")
    a.op(0x1B, 0x15, 6, 0x60, 0x3C)  # p += alen
    a.op(0x84, 3, 0xFF)
    a.jump(0xA7, "sub_lp")

    a.label("sub_done")
    try_e = a.pos()
    a.op(0xB1)
    catch_p = a.pos()
    a.op(0x57, 0xB1)
    cb.add_method(0x000A, "patchCodeTail", "([BI[Ljava/lang/String;)V", a.finish(), max_stack=8, max_locals=8, exc_table=[(try_s, try_e, catch_p, "java/lang/Throwable")])

    # public byte[] transform(ClassLoader l, String name, Class c, ProtectionDomain pd, byte[] buf)
    a = CodeAsm(cb)
    try_s = a.pos()
    a.op(0x2C)  # name
    a.jump(0xC6, "ret_null")
    a.ldc_str("org/lwjgl/glfw/GLFW")
    a.op(0x2C)
    a.invokevirtual("java/lang/String", "equals", "(Ljava/lang/Object;)Z")
    a.jump(0x99, "ret_null")
    a.op(0x19, 5)
    a.jump(0xC6, "ret_null")

    a.op(0x19, 5)
    a.bipush(8)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 7)  # cpCount (local 7)
    a.bipush(10)
    a.op(0x36, 6)  # pos (local 6)
    a.op(0x15, 7)
    a.anewarray("java/lang/String")
    a.op(0x3A, 8)  # utf8s (local 8)

    a.bipush(1)
    a.op(0x36, 9)  # i (local 9)
    a.label("cp_loop")
    a.op(0x15, 9, 0x15, 7)
    a.jump(0xA2, "cp_done")
    a.op(0x19, 5, 0x15, 6, 0x33)
    a.bipush(255)
    a.op(0x7E, 0x36, 10)  # tag
    a.op(0x84, 6, 1)

    a.op(0x15, 10, 0x04)
    a.jump(0xA0, "chk_w4")
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 11)
    a.op(0x84, 6, 2)
    a.op(0x19, 8, 0x15, 9)
    a.new_obj("java/lang/String")
    a.op(0x59, 0x19, 5, 0x15, 6, 0x15, 11)
    a.ldc_str("UTF-8")
    a.invokespecial("java/lang/String", "<init>", "([BIILjava/lang/String;)V")
    a.op(0x53)
    a.op(0x15, 6, 0x15, 11, 0x60, 0x36, 6)
    a.jump(0xA7, "cp_next")

    a.label("chk_w4")
    for t in (3, 4, 9, 10, 11, 12, 17, 18):
        a.op(0x15, 10)
        a.bipush(t)
        a.jump(0x9F, "add4")
    a.op(0x15, 10)
    a.bipush(5)
    a.jump(0x9F, "add8")
    a.op(0x15, 10)
    a.bipush(6)
    a.jump(0x9F, "add8")
    for t in (7, 8, 16, 19, 20):
        a.op(0x15, 10)
        a.bipush(t)
        a.jump(0x9F, "add2")
    a.op(0x15, 10)
    a.bipush(15)
    a.jump(0x9F, "add3")
    a.jump(0xA7, "ret_null")

    a.label("add4")
    a.op(0x84, 6, 4)
    a.jump(0xA7, "cp_next")
    a.label("add8")
    a.op(0x84, 6, 8)
    a.op(0x84, 9, 1)
    a.jump(0xA7, "cp_next")
    a.label("add2")
    a.op(0x84, 6, 2)
    a.jump(0xA7, "cp_next")
    a.label("add3")
    a.op(0x84, 6, 3)

    a.label("cp_next")
    a.op(0x84, 9, 1)
    a.jump(0xA7, "cp_loop")

    a.label("cp_done")
    a.op(0x15, 6, 0x36, 14)  # local 14 = cpEnd
    a.op(0x84, 6, 6)
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.bipush(2)
    a.op(0x68, 0x15, 6, 0x60, 0x05, 0x60, 0x36, 6)

    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 9)
    a.op(0x84, 6, 2)
    a.label("fld_loop")
    a.op(0x15, 9)
    a.jump(0x9E, "fld_done")
    a.op(0x84, 6, 6)
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 10)
    a.op(0x84, 6, 2)
    a.label("fattr_loop")
    a.op(0x15, 10)
    a.jump(0x9E, "fattr_done")
    a.op(0x84, 6, 2)
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u4", "([BI)I")
    a.op(0x15, 6, 0x60, 0x07, 0x60, 0x36, 6)
    a.op(0x84, 10, 0xFF)
    a.jump(0xA7, "fattr_loop")
    a.label("fattr_done")
    a.op(0x84, 9, 0xFF)
    a.jump(0xA7, "fld_loop")

    a.label("fld_done")
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 9)
    a.op(0x84, 6, 2)

    a.label("mth_loop")
    a.op(0x15, 9)
    a.jump(0x9E, "ret_null")
    a.op(0x84, 6, 2)
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 12)
    a.op(0x84, 6, 2)
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 13)
    a.op(0x84, 6, 2)
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 10)
    a.op(0x84, 6, 2)

    a.bipush(0)
    a.op(0x36, 11)
    a.ldc_str("glfwSwapBuffers")
    a.op(0x19, 8, 0x15, 12, 0x32)
    a.invokevirtual("java/lang/String", "equals", "(Ljava/lang/Object;)Z")
    a.jump(0x99, "mattr_loop")
    a.ldc_str("(J)V")
    a.op(0x19, 8, 0x15, 13, 0x32)
    a.invokevirtual("java/lang/String", "equals", "(Ljava/lang/Object;)Z")
    a.jump(0x99, "mattr_loop")
    a.bipush(1)
    a.op(0x36, 11)

    a.label("mattr_loop")
    a.op(0x15, 10)
    a.jump(0x9E, "mattr_done")
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.op(0x36, 12)
    a.op(0x84, 6, 2)
    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u4", "([BI)I")
    a.op(0x36, 13)  # attrLen (local 13)
    a.op(0x84, 6, 4)

    a.op(0x15, 11)
    a.jump(0x99, "skip_mattr")
    a.ldc_str("Code")
    a.op(0x19, 8, 0x15, 12, 0x32)
    a.invokevirtual("java/lang/String", "equals", "(Ljava/lang/Object;)Z")
    a.jump(0x99, "skip_mattr")

    # Found Code attribute for glfwSwapBuffers(J)V at pos
    a.new_obj("java/io/ByteArrayOutputStream")
    a.op(0x59)
    a.op(0x19, 5, 0xBE, 0x10, 120, 0x60)
    a.invokespecial("java/io/ByteArrayOutputStream", "<init>", "(I)V")
    a.op(0x3A, 15)  # out (local 15)

    # 1) Header + cpCount+6 + CP bytes
    a.op(0x19, 15, 0x19, 5, 0x03, 0x10, 8)
    a.invokevirtual("java/io/ByteArrayOutputStream", "write", "([BII)V")
    a.op(0x19, 15, 0x15, 7, 0x10, 6, 0x60)
    a.invokestatic(ME, "writeU2", "(Ljava/io/ByteArrayOutputStream;I)V")
    a.op(0x19, 15, 0x19, 5, 0x10, 10, 0x15, 14, 0x10, 10, 0x64)
    a.invokevirtual("java/io/ByteArrayOutputStream", "write", "([BII)V")

    # 2) Append 6 CP entries
    a.op(0x19, 15)
    a.ldc_str("com/obsidianclient/core/ObsidianShiftRuntime")
    a.invokestatic(ME, "writeUtf8Cp", "(Ljava/io/ByteArrayOutputStream;Ljava/lang/String;)V")
    a.op(0x19, 15, 0x10, 7)
    a.invokevirtual("java/io/ByteArrayOutputStream", "write", "(I)V")
    a.op(0x19, 15, 0x15, 7)
    a.invokestatic(ME, "writeU2", "(Ljava/io/ByteArrayOutputStream;I)V")
    a.op(0x19, 15)
    a.ldc_str("onFrameSwap")
    a.invokestatic(ME, "writeUtf8Cp", "(Ljava/io/ByteArrayOutputStream;Ljava/lang/String;)V")
    a.op(0x19, 15)
    a.ldc_str("(J)V")
    a.invokestatic(ME, "writeUtf8Cp", "(Ljava/io/ByteArrayOutputStream;Ljava/lang/String;)V")
    a.op(0x19, 15, 0x10, 12)
    a.invokevirtual("java/io/ByteArrayOutputStream", "write", "(I)V")
    a.op(0x19, 15, 0x15, 7, 0x05, 0x60)
    a.invokestatic(ME, "writeU2", "(Ljava/io/ByteArrayOutputStream;I)V")
    a.op(0x19, 15, 0x15, 7, 0x06, 0x60)
    a.invokestatic(ME, "writeU2", "(Ljava/io/ByteArrayOutputStream;I)V")
    a.op(0x19, 15, 0x10, 10)
    a.invokevirtual("java/io/ByteArrayOutputStream", "write", "(I)V")
    a.op(0x19, 15, 0x15, 7, 0x04, 0x60)
    a.invokestatic(ME, "writeU2", "(Ljava/io/ByteArrayOutputStream;I)V")
    a.op(0x19, 15, 0x15, 7, 0x07, 0x60)
    a.invokestatic(ME, "writeU2", "(Ljava/io/ByteArrayOutputStream;I)V")

    # 3) Write [cpEnd .. pos - 4)
    a.op(0x19, 15, 0x19, 5, 0x15, 14, 0x15, 6, 0x07, 0x64, 0x15, 14, 0x64)
    a.invokevirtual("java/io/ByteArrayOutputStream", "write", "([BII)V")

    # 4) Write attrLen+4, max(maxStack, 2), maxLocals, origCodeLen+4
    a.op(0x19, 15, 0x15, 13, 0x07, 0x60)
    a.invokestatic(ME, "writeU4", "(Ljava/io/ByteArrayOutputStream;I)V")

    a.op(0x19, 5, 0x15, 6)
    a.invokestatic(ME, "u2", "([BI)I")
    a.bipush(2)
    a.invokestatic("java/lang/Math", "max", "(II)I")
    a.op(0x36, 12)
    a.op(0x19, 15, 0x15, 12)
    a.invokestatic(ME, "writeU2", "(Ljava/io/ByteArrayOutputStream;I)V")

    a.op(0x19, 15, 0x19, 5, 0x15, 6, 0x05, 0x60, 0x05)
    a.invokevirtual("java/io/ByteArrayOutputStream", "write", "([BII)V")

    a.op(0x19, 5, 0x15, 6, 0x07, 0x60)
    a.invokestatic(ME, "u4", "([BI)I")
    a.op(0x36, 16)  # origCodeLen (local 16)
    a.op(0x19, 15, 0x15, 16, 0x07, 0x60)
    a.invokestatic(ME, "writeU4", "(Ljava/io/ByteArrayOutputStream;I)V")

    # 5) Inject 4 bytes: lload_0, invokestatic, mrefIdx
    a.op(0x19, 15, 0x10, 0x1E)
    a.invokevirtual("java/io/ByteArrayOutputStream", "write", "(I)V")
    a.op(0x19, 15, 0x11, 0, 0xB8)
    a.invokevirtual("java/io/ByteArrayOutputStream", "write", "(I)V")
    a.op(0x19, 15, 0x15, 7, 0x08, 0x60)
    a.invokestatic(ME, "writeU2", "(Ljava/io/ByteArrayOutputStream;I)V")

    # Save tailStart in output = out.size() + origCodeLen
    a.op(0x19, 15)
    a.invokevirtual("java/io/ByteArrayOutputStream", "size", "()I")
    a.op(0x15, 16, 0x60, 0x36, 17)  # tailStart (local 17)

    # 6) Write remaining bytes [pos + 8 .. buf.length)
    a.op(0x19, 15, 0x19, 5, 0x15, 6, 0x10, 8, 0x60, 0x19, 5, 0xBE, 0x15, 6, 0x10, 8, 0x60, 0x64)
    a.invokevirtual("java/io/ByteArrayOutputStream", "write", "([BII)V")

    a.op(0x19, 15)
    a.invokevirtual("java/io/ByteArrayOutputStream", "toByteArray", "()[B")
    a.op(0x3A, 18)  # resBytes (local 18)
    # Patch StackMapTable & LineNumberTable offsets (+4) so Java 8-25 verifier passes 100%
    a.op(0x19, 18, 0x15, 17, 0x19, 8)
    a.invokestatic(ME, "patchCodeTail", "([BI[Ljava/lang/String;)V")
    a.op(0x19, 18, 0xB0)

    a.label("skip_mattr")
    a.op(0x15, 6, 0x15, 13, 0x60, 0x36, 6)
    a.op(0x84, 10, 0xFF)
    a.jump(0xA7, "mattr_loop")

    a.label("mattr_done")
    a.op(0x84, 9, 0xFF)
    a.jump(0xA7, "mth_loop")

    a.label("ret_null")
    a.op(0x01, 0xB0)
    try_e = a.pos()
    catch_p = a.pos()
    a.op(0x57, 0x01, 0xB0)

    cb.add_method(
        0x0001,
        "transform",
        "(Ljava/lang/ClassLoader;Ljava/lang/String;Ljava/lang/Class;Ljava/security/ProtectionDomain;[B)[B",
        a.finish(),
        max_stack=10,
        max_locals=19,
        exc_table=[(try_s, try_e, catch_p, "java/lang/Throwable")],
    )
    return cb.build()

def build_shift_runtime() -> bytes:
    """Pure Java 5 bytecode runtime for Obsidian Shift GUI (GLFW Right Shift, Live FPS/RAM telemetry, Fullscreen VSync=0 lock)."""
    ME = "com/obsidianclient/core/ObsidianShiftRuntime"
    cb = ClassBuilder(ME)
    cb.add_field(0x0049, "initialized", "Z")
    cb.add_field(0x0049, "shiftGuiOpen", "Z")
    cb.add_field(0x0049, "editHudMode", "Z")
    cb.add_field(0x0049, "toggleSprintActive", "Z")
    cb.add_field(0x0049, "fullbrightActive", "Z")
    cb.add_field(0x0049, "prevRightShift", "Z")
    cb.add_field(0x0049, "currentFps", "I")
    cb.add_field(0x0049, "frameCount", "I")
    cb.add_field(0x0049, "lastFpsTickMs", "J")
    cb.add_field(0x0049, "lastVsyncMs", "J")
    cb.add_field(0x0049, "lastKeyPollNs", "J")
    cb.add_field(0x0049, "glfwGetKeyMethod", "Ljava/lang/reflect/Method;")
    cb.add_field(0x0049, "glfwSetInputModeMethod", "Ljava/lang/reflect/Method;")
    cb.add_field(0x0049, "glfwSwapIntervalMethod", "Ljava/lang/reflect/Method;")
    cb.add_field(0x0049, "glfwGetWindowAttribMethod", "Ljava/lang/reflect/Method;")
    cb.add_field(0x0049, "glfwGetWindowPosMethod", "Ljava/lang/reflect/Method;")
    cb.add_field(0x0049, "glfwGetWindowSizeMethod", "Ljava/lang/reflect/Method;")
    cb.add_field(0x0049, "winFocused", "I")
    cb.add_field(0x0049, "winX", "I")
    cb.add_field(0x0049, "winY", "I")
    cb.add_field(0x0049, "winW", "I")
    cb.add_field(0x0049, "winH", "I")
    cb.add_field(0x0049, "bufA", "[I")
    cb.add_field(0x0049, "bufB", "[I")
    cb.add_field(0x0049, "flagPath", "Ljava/lang/String;")
    cb.add_field(0x0049, "hudLivePath", "Ljava/lang/String;")
    cb.add_default_ctor()

    # public static synchronized void init()
    a = CodeAsm(cb)
    a.getstatic(ME, "initialized", "Z")
    a.jump(0x9A, "done")
    a.bipush(1)
    a.putstatic(ME, "initialized", "Z")
    a.bipush(1)
    a.putstatic(ME, "toggleSprintActive", "Z")
    a.bipush(1)
    a.putstatic(ME, "winFocused", "I")
    a.bipush(1)
    a.op(0xBC, 10)
    a.putstatic(ME, "bufA", "[I")
    a.bipush(1)
    a.op(0xBC, 10)
    a.putstatic(ME, "bufB", "[I")
    a.invokestatic("java/lang/System", "currentTimeMillis", "()J")
    a.putstatic(ME, "lastFpsTickMs", "J")
    try_s = a.pos()
    a.ldc_str("obsidian.shiftgui_config")
    a.invokestatic("java/lang/System", "getProperty", "(Ljava/lang/String;)Ljava/lang/String;")
    a.op(0x4C)  # astore_1 (cfgStr)
    a.op(0x2B)
    a.jump(0xC6, "no_cfg")
    a.new_obj("java/io/File")
    a.op(0x59, 0x2B)
    a.invokespecial("java/io/File", "<init>", "(Ljava/lang/String;)V")
    a.invokevirtual("java/io/File", "getParentFile", "()Ljava/io/File;")
    a.op(0x4D)  # astore_2 (parent)
    a.op(0x2C)
    a.jump(0xC6, "no_cfg")
    a.new_obj("java/io/File")
    a.op(0x59, 0x2C)
    a.ldc_str("obsidian-shiftgui-toggle.flag")
    a.invokespecial("java/io/File", "<init>", "(Ljava/io/File;Ljava/lang/String;)V")
    a.invokevirtual("java/io/File", "getAbsolutePath", "()Ljava/lang/String;")
    a.putstatic(ME, "flagPath", "Ljava/lang/String;")
    a.new_obj("java/io/File")
    a.op(0x59, 0x2C)
    a.ldc_str("obsidian-hud-live.json")
    a.invokespecial("java/io/File", "<init>", "(Ljava/io/File;Ljava/lang/String;)V")
    a.invokevirtual("java/io/File", "getAbsolutePath", "()Ljava/lang/String;")
    a.putstatic(ME, "hudLivePath", "Ljava/lang/String;")
    a.label("no_cfg")
    try_e = a.pos()
    a.jump(0xA7, "done")
    catch_p = a.pos()
    a.op(0x57)
    a.label("done")
    a.op(0xB1)
    cb.add_method(0x0029, "init", "()V", a.finish(), max_stack=5, max_locals=3, exc_table=[(try_s, try_e, catch_p, "java/lang/Throwable")])

    # public static void triggerToggle()
    a = CodeAsm(cb)
    try_s = a.pos()
    a.getstatic(ME, "flagPath", "Ljava/lang/String;")
    a.op(0x4B)  # astore_0
    a.op(0x2A)
    a.jump(0xC6, "done")
    a.new_obj("java/io/FileOutputStream")
    a.op(0x59, 0x2A)
    a.invokespecial("java/io/FileOutputStream", "<init>", "(Ljava/lang/String;)V")
    a.op(0x4C)  # astore_1 (fos)
    a.op(0x2B, 0x10, 49)  # '1'
    a.invokevirtual("java/io/FileOutputStream", "write", "(I)V")
    a.op(0x2B)
    a.invokevirtual("java/io/FileOutputStream", "close", "()V")
    try_e = a.pos()
    a.label("done")
    a.op(0xB1)
    catch_p = a.pos()
    a.op(0x57, 0xB1)
    cb.add_method(0x0009, "triggerToggle", "()V", a.finish(), max_stack=4, max_locals=2, exc_table=[(try_s, try_e, catch_p, "java/lang/Throwable")])

    # public static void writeHudLive(int fps)
    a = CodeAsm(cb)
    try_s = a.pos()
    a.getstatic(ME, "hudLivePath", "Ljava/lang/String;")
    a.op(0x4C)  # astore_1 (path)
    a.op(0x2B)
    a.jump(0xC6, "done")
    # Compute usedMB and maxMB
    a.invokestatic("java/lang/Runtime", "getRuntime", "()Ljava/lang/Runtime;")
    a.op(0x4D)  # astore_2 (rt)
    a.op(0x2C)
    a.invokevirtual("java/lang/Runtime", "totalMemory", "()J")
    a.op(0x2C)
    a.invokevirtual("java/lang/Runtime", "freeMemory", "()J")
    a.op(0x65)  # lsub
    a.bipush(20)
    a.op(0x7B)  # lshr (>> 20 -> MB)
    a.op(0x88, 0x3E)  # l2i, istore_3 (usedMB)
    a.op(0x2C)
    a.invokevirtual("java/lang/Runtime", "maxMemory", "()J")
    a.bipush(20)
    a.op(0x7B)
    a.op(0x88, 0x36, 4)  # l2i, istore 4 (maxMB)
    # Build JSON string: {"fps":<fps>,"mem_used_mb":<used>,"mem_max_mb":<max>}
    a.new_obj("java/lang/StringBuilder")
    a.op(0x59)
    a.ldc_str('{"fps":')
    a.invokespecial("java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V")
    a.op(0x1A)  # iload_0 (fps)
    a.invokevirtual("java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;")
    a.ldc_str(',"mem_used_mb":')
    a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
    a.op(0x1D)  # iload_3 (usedMB)
    a.invokevirtual("java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;")
    a.ldc_str(',"mem_max_mb":')
    a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
    a.op(0x15, 4)  # iload 4 (maxMB)
    a.invokevirtual("java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;")
    a.ldc_str(',"focused":')
    a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
    a.getstatic(ME, "winFocused", "I")
    a.invokevirtual("java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;")
    a.ldc_str(',"wx":')
    a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
    a.getstatic(ME, "winX", "I")
    a.invokevirtual("java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;")
    a.ldc_str(',"wy":')
    a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
    a.getstatic(ME, "winY", "I")
    a.invokevirtual("java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;")
    a.ldc_str(',"ww":')
    a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
    a.getstatic(ME, "winW", "I")
    a.invokevirtual("java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;")
    a.ldc_str(',"wh":')
    a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
    a.getstatic(ME, "winH", "I")
    a.invokevirtual("java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;")
    a.ldc_str('}')
    a.invokevirtual("java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;")
    a.invokevirtual("java/lang/StringBuilder", "toString", "()Ljava/lang/String;")
    a.ldc_str("UTF-8")
    a.invokevirtual("java/lang/String", "getBytes", "(Ljava/lang/String;)[B")
    a.op(0x3A, 5)  # astore 5 (bytes)
    a.new_obj("java/io/FileOutputStream")
    a.op(0x59, 0x2B)
    a.invokespecial("java/io/FileOutputStream", "<init>", "(Ljava/lang/String;)V")
    a.op(0x3A, 6)  # astore 6 (fos)
    a.op(0x19, 6, 0x19, 5)
    a.invokevirtual("java/io/FileOutputStream", "write", "([B)V")
    a.op(0x19, 6)
    a.invokevirtual("java/io/FileOutputStream", "close", "()V")
    try_e = a.pos()
    a.label("done")
    a.op(0xB1)
    catch_p = a.pos()
    a.op(0x57, 0xB1)
    cb.add_method(0x0009, "writeHudLive", "(I)V", a.finish(), max_stack=6, max_locals=7, exc_table=[(try_s, try_e, catch_p, "java/lang/Throwable")])

    # public static void toggleMenu()
    a = CodeAsm(cb)
    a.getstatic(ME, "shiftGuiOpen", "Z")
    a.jump(0x9A, "close_it")
    a.bipush(1)
    a.putstatic(ME, "shiftGuiOpen", "Z")
    a.getstatic("java/lang/System", "out", "Ljava/io/PrintStream;")
    a.ldc_str("[ObsidianClient] Right Shift -> Shift GUI OPEN")
    a.invokevirtual("java/io/PrintStream", "println", "(Ljava/lang/String;)V")
    a.invokestatic(ME, "triggerToggle", "()V")
    a.op(0xB1)
    a.label("close_it")
    a.bipush(0)
    a.putstatic(ME, "shiftGuiOpen", "Z")
    a.getstatic("java/lang/System", "out", "Ljava/io/PrintStream;")
    a.ldc_str("[ObsidianClient] Right Shift -> Shift GUI CLOSED")
    a.invokevirtual("java/io/PrintStream", "println", "(Ljava/lang/String;)V")
    a.invokestatic(ME, "triggerToggle", "()V")
    a.op(0xB1)
    cb.add_method(0x0009, "toggleMenu", "()V", a.finish(), max_stack=3, max_locals=1)

    # public static void onFrameSwap(long window)
    a = CodeAsm(cb)
    try_s = a.pos()
    # The opt-in native renderer owns input and paints before the frame swap.
    a.ldc_str("obsidian.native_gui")
    a.ldc_str("false")
    a.invokestatic("java/lang/System", "getProperty", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;")
    a.invokestatic("java/lang/Boolean", "parseBoolean", "(Ljava/lang/String;)Z")
    a.jump(0x99, "legacy_overlay")
    a.op(0x1E)  # lload_0
    a.invokestatic("com/obsidianclient/nativegui/NativeGui", "onFrame", "(J)V")
    a.op(0xB1)
    a.label("legacy_overlay")
    # 1) Increment frameCount and update real FPS every 400ms
    a.getstatic(ME, "frameCount", "I")
    a.bipush(1)
    a.op(0x60)  # iadd
    a.putstatic(ME, "frameCount", "I")

    a.invokestatic("java/lang/System", "currentTimeMillis", "()J")
    a.op(0x37, 4)  # lstore 4 (nowMs)
    a.op(0x16, 4)  # lload 4
    a.getstatic(ME, "lastFpsTickMs", "J")
    a.op(0x65)  # lsub (elapsedMs)
    a.op(0x5C)  # dup2
    a.ldc_long(400)
    a.op(0x94)  # lcmp
    a.jump(0x9B, "no_fps_flush")  # iflt
    # elapsedMs >= 400: fps = (int)(frameCount * 1000L / elapsedMs)
    a.op(0x37, 6)  # lstore 6 (elapsedMs)
    a.getstatic(ME, "frameCount", "I")
    a.op(0x85)  # i2l
    a.ldc_long(1000)
    a.op(0x69)  # lmul
    a.op(0x16, 6)
    a.op(0x6D)  # ldiv
    a.op(0x88)  # l2i
    a.putstatic(ME, "currentFps", "I")
    geometry_try_s = a.pos()
    # Update winFocused, winX, winY, winW, winH right before flushing JSON
    a.getstatic(ME, "glfwGetWindowAttribMethod", "Ljava/lang/reflect/Method;")
    a.jump(0xC6, "skip_win_query")
    a.getstatic(ME, "glfwGetWindowAttribMethod", "Ljava/lang/reflect/Method;")
    a.op(0x01)
    a.bipush(2)
    a.anewarray("java/lang/Object")
    a.op(0x59, 0x03, 0x1E)
    a.invokestatic("java/lang/Long", "valueOf", "(J)Ljava/lang/Long;")
    a.op(0x53)
    a.op(0x59, 0x04)
    a.ldc_int(131073)  # GLFW_FOCUSED = 0x20001
    a.invokestatic("java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;")
    a.op(0x53)
    a.invokevirtual("java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;")
    a.checkcast("java/lang/Integer")
    a.invokevirtual("java/lang/Integer", "intValue", "()I")
    a.putstatic(ME, "winFocused", "I")

    a.getstatic(ME, "glfwGetWindowPosMethod", "Ljava/lang/reflect/Method;")
    a.jump(0xC6, "skip_win_query")
    a.getstatic(ME, "glfwGetWindowPosMethod", "Ljava/lang/reflect/Method;")
    a.op(0x01)
    a.bipush(3)
    a.anewarray("java/lang/Object")
    a.op(0x59, 0x03, 0x1E)
    a.invokestatic("java/lang/Long", "valueOf", "(J)Ljava/lang/Long;")
    a.op(0x53)
    a.op(0x59, 0x04)
    a.getstatic(ME, "bufA", "[I")
    a.op(0x53)
    a.op(0x59, 0x05)
    a.getstatic(ME, "bufB", "[I")
    a.op(0x53)
    a.invokevirtual("java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;")
    a.op(0x57)
    a.getstatic(ME, "bufA", "[I")
    a.op(0x03, 0x2E)
    a.putstatic(ME, "winX", "I")
    a.getstatic(ME, "bufB", "[I")
    a.op(0x03, 0x2E)
    a.putstatic(ME, "winY", "I")

    a.getstatic(ME, "glfwGetWindowSizeMethod", "Ljava/lang/reflect/Method;")
    a.jump(0xC6, "skip_win_query")
    a.getstatic(ME, "glfwGetWindowSizeMethod", "Ljava/lang/reflect/Method;")
    a.op(0x01)
    a.bipush(3)
    a.anewarray("java/lang/Object")
    a.op(0x59, 0x03, 0x1E)
    a.invokestatic("java/lang/Long", "valueOf", "(J)Ljava/lang/Long;")
    a.op(0x53)
    a.op(0x59, 0x04)
    a.getstatic(ME, "bufA", "[I")
    a.op(0x53)
    a.op(0x59, 0x05)
    a.getstatic(ME, "bufB", "[I")
    a.op(0x53)
    a.invokevirtual("java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;")
    a.op(0x57)
    a.getstatic(ME, "bufA", "[I")
    a.op(0x03, 0x2E)
    a.putstatic(ME, "winW", "I")
    a.getstatic(ME, "bufB", "[I")
    a.op(0x03, 0x2E)
    a.putstatic(ME, "winH", "I")
    a.label("skip_win_query")
    geometry_try_e = a.pos()
    a.jump(0xA7, "geometry_done")
    geometry_catch = a.pos()
    a.op(0x57)  # Window geometry is optional, especially on Wayland.
    a.label("geometry_done")
    a.getstatic(ME, "currentFps", "I")
    a.invokestatic(ME, "writeHudLive", "(I)V")
    a.bipush(0)
    a.putstatic(ME, "frameCount", "I")
    a.op(0x16, 4)
    a.putstatic(ME, "lastFpsTickMs", "J")
    a.jump(0xA7, "after_fps")
    a.label("no_fps_flush")
    a.op(0x58)  # pop2 (elapsedMs)
    a.label("after_fps")

    # 3) Poll Right Shift (GLFW_KEY_RIGHT_SHIFT = 344) at 50Hz (every 20ms)
    a.invokestatic("java/lang/System", "nanoTime", "()J")
    a.op(0x41)  # lstore_2 (nowNs)
    a.op(0x20)  # lload_2
    a.getstatic(ME, "lastKeyPollNs", "J")
    a.op(0x65)  # lsub
    a.ldc_long(20000000)
    a.op(0x94)  # lcmp
    a.jump(0x9B, "skip_key")  # iflt
    a.op(0x20)
    a.putstatic(ME, "lastKeyPollNs", "J")

    a.getstatic(ME, "glfwGetKeyMethod", "Ljava/lang/reflect/Method;")
    a.jump(0xC7, "have_method")
    a.ldc_str("org.lwjgl.glfw.GLFW")
    a.bipush(0)
    a.invokestatic("java/lang/Thread", "currentThread", "()Ljava/lang/Thread;")
    a.invokevirtual("java/lang/Thread", "getContextClassLoader", "()Ljava/lang/ClassLoader;")
    a.invokestatic("java/lang/Class", "forName", "(Ljava/lang/String;ZLjava/lang/ClassLoader;)Ljava/lang/Class;")
    a.op(0x3A, 8)  # astore 8 (glfwClass)

    a.op(0x19, 8)
    a.ldc_str("glfwGetKey")
    a.bipush(2)
    a.anewarray("java/lang/Class")
    a.op(0x59, 0x03)
    a.getstatic("java/lang/Long", "TYPE", "Ljava/lang/Class;")
    a.op(0x53)
    a.op(0x59, 0x04)
    a.getstatic("java/lang/Integer", "TYPE", "Ljava/lang/Class;")
    a.op(0x53)
    a.invokevirtual("java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;")
    a.putstatic(ME, "glfwGetKeyMethod", "Ljava/lang/reflect/Method;")

    a.op(0x19, 8)
    a.ldc_str("glfwSetInputMode")
    a.bipush(3)
    a.anewarray("java/lang/Class")
    a.op(0x59, 0x03)
    a.getstatic("java/lang/Long", "TYPE", "Ljava/lang/Class;")
    a.op(0x53)
    a.op(0x59, 0x04)
    a.getstatic("java/lang/Integer", "TYPE", "Ljava/lang/Class;")
    a.op(0x53)
    a.op(0x59, 0x05)
    a.getstatic("java/lang/Integer", "TYPE", "Ljava/lang/Class;")
    a.op(0x53)
    a.invokevirtual("java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;")
    a.putstatic(ME, "glfwSetInputModeMethod", "Ljava/lang/reflect/Method;")

    a.op(0x19, 8)
    a.ldc_str("glfwSwapInterval")
    a.bipush(1)
    a.anewarray("java/lang/Class")
    a.op(0x59, 0x03)
    a.getstatic("java/lang/Integer", "TYPE", "Ljava/lang/Class;")
    a.op(0x53)
    a.invokevirtual("java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;")
    a.putstatic(ME, "glfwSwapIntervalMethod", "Ljava/lang/reflect/Method;")

    a.op(0x19, 8)
    a.ldc_str("glfwGetWindowAttrib")
    a.bipush(2)
    a.anewarray("java/lang/Class")
    a.op(0x59, 0x03)
    a.getstatic("java/lang/Long", "TYPE", "Ljava/lang/Class;")
    a.op(0x53)
    a.op(0x59, 0x04)
    a.getstatic("java/lang/Integer", "TYPE", "Ljava/lang/Class;")
    a.op(0x53)
    a.invokevirtual("java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;")
    a.putstatic(ME, "glfwGetWindowAttribMethod", "Ljava/lang/reflect/Method;")

    a.op(0x19, 8)
    a.ldc_str("glfwGetWindowPos")
    a.bipush(3)
    a.anewarray("java/lang/Class")
    a.op(0x59, 0x03)
    a.getstatic("java/lang/Long", "TYPE", "Ljava/lang/Class;")
    a.op(0x53)
    a.op(0x59, 0x04)
    a.getstatic(ME, "bufA", "[I")
    a.invokevirtual("java/lang/Object", "getClass", "()Ljava/lang/Class;")
    a.op(0x53)
    a.op(0x59, 0x05)
    a.getstatic(ME, "bufB", "[I")
    a.invokevirtual("java/lang/Object", "getClass", "()Ljava/lang/Class;")
    a.op(0x53)
    a.invokevirtual("java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;")
    a.putstatic(ME, "glfwGetWindowPosMethod", "Ljava/lang/reflect/Method;")

    a.op(0x19, 8)
    a.ldc_str("glfwGetWindowSize")
    a.bipush(3)
    a.anewarray("java/lang/Class")
    a.op(0x59, 0x03)
    a.getstatic("java/lang/Long", "TYPE", "Ljava/lang/Class;")
    a.op(0x53)
    a.op(0x59, 0x04)
    a.getstatic(ME, "bufA", "[I")
    a.invokevirtual("java/lang/Object", "getClass", "()Ljava/lang/Class;")
    a.op(0x53)
    a.op(0x59, 0x05)
    a.getstatic(ME, "bufB", "[I")
    a.invokevirtual("java/lang/Object", "getClass", "()Ljava/lang/Class;")
    a.op(0x53)
    a.invokevirtual("java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;")
    a.putstatic(ME, "glfwGetWindowSizeMethod", "Ljava/lang/reflect/Method;")

    a.label("have_method")
    a.getstatic(ME, "glfwGetKeyMethod", "Ljava/lang/reflect/Method;")
    a.op(0x01)
    a.bipush(2)
    a.anewarray("java/lang/Object")
    a.op(0x59, 0x03, 0x1E)  # dup, iconst_0, lload_0
    a.invokestatic("java/lang/Long", "valueOf", "(J)Ljava/lang/Long;")
    a.op(0x53)
    a.op(0x59, 0x04)
    a.bipush(344)  # GLFW_KEY_RIGHT_SHIFT = 344
    a.invokestatic("java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;")
    a.op(0x53)
    a.invokevirtual("java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;")
    a.checkcast("java/lang/Integer")
    a.invokevirtual("java/lang/Integer", "intValue", "()I")
    a.bipush(1)
    a.jump(0xA0, "not_down")
    a.getstatic(ME, "prevRightShift", "Z")
    a.jump(0x9A, "still_down")
    a.bipush(1)
    a.putstatic(ME, "prevRightShift", "Z")
    a.invokestatic(ME, "toggleMenu", "()V")
    a.getstatic(ME, "shiftGuiOpen", "Z")
    a.jump(0x99, "still_down")
    a.getstatic(ME, "glfwSetInputModeMethod", "Ljava/lang/reflect/Method;")
    a.jump(0xC6, "still_down")
    a.getstatic(ME, "glfwSetInputModeMethod", "Ljava/lang/reflect/Method;")
    a.op(0x01)
    a.bipush(3)
    a.anewarray("java/lang/Object")
    a.op(0x59, 0x03, 0x1E)
    a.invokestatic("java/lang/Long", "valueOf", "(J)Ljava/lang/Long;")
    a.op(0x53)
    a.op(0x59, 0x04)
    a.ldc_int(208897)
    a.invokestatic("java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;")
    a.op(0x53)
    a.op(0x59, 0x05)
    a.ldc_int(212993)
    a.invokestatic("java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;")
    a.op(0x53)
    a.invokevirtual("java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;")
    a.op(0x57)
    a.label("still_down")
    a.jump(0xA7, "skip_key")
    a.label("not_down")
    a.bipush(0)
    a.putstatic(ME, "prevRightShift", "Z")

    a.label("skip_key")
    try_e = a.pos()
    a.op(0xB1)
    catch_p = a.pos()
    a.op(0x57, 0xB1)
    cb.add_method(
        0x0009,
        "onFrameSwap",
        "(J)V",
        a.finish(),
        max_stack=8,
        max_locals=9,
        exc_table=[(geometry_try_s, geometry_try_e, geometry_catch, "java/lang/Throwable"), (try_s, try_e, catch_p, "java/lang/Throwable")],
    )

    return cb.build()

def build_governor() -> bytes:
    ME = "com/obsidianclient/core/ObsidianGovernor"
    ENG = "com/obsidianclient/core/ObsidianTurboEngine"
    cb = ClassBuilder(ME, interfaces=["java/lang/Runnable"])
    cb.add_default_ctor()

    a = CodeAsm(cb)
    a.label("loop")
    try_s = a.pos()
    a.ldc_long(4000)
    a.invokestatic("java/lang/Thread", "sleep", "(J)V")
    a.invokestatic(ENG, "tuneAllThreads", "()I")
    a.op(0x57)
    a.ldc_str("running")
    a.invokestatic(ENG, "writeTelemetry", "(Ljava/lang/String;)V")
    try_e = a.pos()
    a.jump(0xA7, "loop")

    catch_int = a.pos()
    a.op(0x57, 0xB1)  # pop, return on InterruptedException

    catch_any = a.pos()
    a.op(0x57)
    a.jump(0xA7, "loop")

    cb.add_method(
        0x0001,
        "run",
        "()V",
        a.finish(),
        max_stack=2,
        max_locals=1,
        exc_table=[
            (try_s, try_e, catch_int, "java/lang/InterruptedException"),
            (try_s, try_e, catch_any, "java/lang/Throwable"),
        ],
    )
    return cb.build()


def build_shutdown_hook() -> bytes:
    ME = "com/obsidianclient/core/ObsidianShutdownHook"
    ENG = "com/obsidianclient/core/ObsidianTurboEngine"
    cb = ClassBuilder(ME, interfaces=["java/lang/Runnable"])
    cb.add_default_ctor()
    a = CodeAsm(cb)
    a.ldc_str("stopped")
    a.invokestatic(ENG, "writeTelemetry", "(Ljava/lang/String;)V")
    a.op(0xB1)
    cb.add_method(0x0001, "run", "()V", a.finish(), max_stack=1, max_locals=1)
    return cb.build()


def build_fabric_prelaunch() -> bytes:
    cb = ClassBuilder(
        "com/obsidianclient/core/FabricPreLaunch",
        interfaces=["net/fabricmc/loader/api/entrypoint/PreLaunchEntrypoint"],
    )
    cb.add_default_ctor()
    a = CodeAsm(cb)
    a.ldc_str("fabric-prelaunch")
    a.invokestatic("com/obsidianclient/core/ObsidianTurboEngine", "init", "(Ljava/lang/String;)V")
    a.op(0xB1)
    cb.add_method(0x0001, "onPreLaunch", "()V", a.finish(), max_stack=1, max_locals=1)
    return cb.build()


def build_fabric_client() -> bytes:
    cb = ClassBuilder(
        "com/obsidianclient/core/FabricEntrypoint",
        interfaces=["net/fabricmc/api/ClientModInitializer"],
    )
    cb.add_default_ctor()
    a = CodeAsm(cb)
    a.ldc_str("fabric")
    a.invokestatic("com/obsidianclient/core/ObsidianTurboEngine", "init", "(Ljava/lang/String;)V")
    a.op(0xB1)
    cb.add_method(0x0001, "onInitializeClient", "()V", a.finish(), max_stack=1, max_locals=1)
    return cb.build()


def build_forge_entrypoint(cls_name: str, ann_desc: str, loader_tag: str) -> bytes:
    cb = ClassBuilder(cls_name)
    cb.add_runtime_annotation(ann_desc, {"value": "obsidianclient"})
    a = CodeAsm(cb)
    a.op(0x2A)
    a.invokespecial("java/lang/Object", "<init>", "()V")
    a.ldc_str(loader_tag)
    a.invokestatic("com/obsidianclient/core/ObsidianTurboEngine", "init", "(Ljava/lang/String;)V")
    a.op(0xB1)
    cb.add_method(0x0001, "<init>", "()V", a.finish(), max_stack=2, max_locals=1)
    return cb.build()


def main() -> None:
    source = ROOT / "native_gui" / "src" / "com" / "obsidianclient" / "nativegui" / "NativeGui.java"
    build = ROOT / "native_gui" / "build"
    build.mkdir(parents=True, exist_ok=True)
    javac = shutil.which("javac")
    compiler = [javac] if javac else ["java", "-m", "jdk.compiler/com.sun.tools.javac.Main"]
    subprocess.run(compiler + ["-source", "8", "-target", "8", "-Xlint:-options", "-d", str(build), str(source)], check=True)
    OUT_JAR.parent.mkdir(parents=True, exist_ok=True)
    fabric_mod_json = """{
  "schemaVersion": 1,
  "id": "obsidianclient",
  "version": "2.4.0",
  "name": "ObsidianClient Core",
  "description": "Internal ObsidianClient engine v2 for 1.20+ performance, thread governing, JOML math & launcher telemetry.",
  "authors": ["ObsidianClient"],
  "environment": "client",
  "entrypoints": {
    "preLaunch": ["com.obsidianclient.core.FabricPreLaunch"],
    "client": ["com.obsidianclient.core.FabricEntrypoint"]
  },
  "depends": {"minecraft": ">=1.20"},
  "custom": {"modmenu": {"badges": ["library"], "parent": "minecraft"}}
}
"""
    quilt_mod_json = """{
  "schema_version": 1,
  "quilt_loader": {
    "group": "com.obsidianclient",
    "id": "obsidianclient",
    "version": "2.4.0",
    "metadata": {"name": "ObsidianClient Core"},
    "intermediate_mappings": "net.fabricmc:intermediary",
    "entrypoints": {
      "client_init": ["com.obsidianclient.core.FabricEntrypoint"]
    }
  }
}
"""
    mods_toml = """modLoader="javafml"
loaderVersion="[1,)"
license="All Rights Reserved"

[[mods]]
modId="obsidianclient"
version="2.4.0"
displayName="ObsidianClient Core"
displayTest="IGNORE_ALL_VERSION"
description="Internal ObsidianClient engine v2 for 1.20+ performance, thread governing, JOML math & launcher telemetry."
"""
    neoforge_toml = """modLoader="javafml"
loaderVersion="[1,)"
license="All Rights Reserved"

[[mods]]
modId="obsidianclient"
version="2.4.0"
displayName="ObsidianClient Core"
displayTest="IGNORE_ALL_VERSION"
description="Internal ObsidianClient engine v2 for 1.20+ performance, thread governing, JOML math & launcher telemetry."
"""
    manifest = "Manifest-Version: 1.0\nImplementation-Title: ObsidianClient Core\nImplementation-Version: 2.4.0\nMain-Class: com.obsidianclient.core.ObsidianTurboEngine\nPremain-Class: com.obsidianclient.core.ObsidianTurboEngine\n"

    with zipfile.ZipFile(OUT_JAR, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("META-INF/MANIFEST.MF", manifest)
        zf.writestr("META-INF/mods.toml", mods_toml)
        zf.writestr("META-INF/neoforge.mods.toml", neoforge_toml)
        zf.writestr("fabric.mod.json", fabric_mod_json)
        zf.writestr("quilt.mod.json", quilt_mod_json)
        # Built-in un-disableable music mute (part of mod assets, cannot be disabled in Resource Packs)
        from launcher.fps_optimizer import MINECRAFT_MUSIC_EVENTS
        import json as _json
        _pack_meta = {
            "pack": {
                "pack_format": 34,
                "supported_formats": {"min_inclusive": 1, "max_inclusive": 999},
                "min_format": 1,
                "max_format": 999,
                "description": "ObsidianClient Built-In Music Mute",
            }
        }
        _sounds_map = {ev: {"replace": True, "sounds": []} for ev in MINECRAFT_MUSIC_EVENTS}
        zf.writestr("pack.mcmeta", _json.dumps(_pack_meta, indent=2) + "\n")
        zf.writestr("assets/minecraft/sounds.json", _json.dumps(_sounds_map, indent=2) + "\n")
        zf.writestr("com/obsidianclient/core/ObsidianTurboEngine.class", build_turbo_engine())
        zf.writestr("com/obsidianclient/core/GlfwVsyncTransformer.class", build_glfw_transformer())
        zf.writestr("com/obsidianclient/core/ObsidianShiftTransformer.class", build_shift_transformer())
        zf.writestr("com/obsidianclient/core/ObsidianShiftRuntime.class", build_shift_runtime())
        zf.write(build / "com/obsidianclient/nativegui/NativeGui.class", "com/obsidianclient/nativegui/NativeGui.class")
        zf.writestr("com/obsidianclient/core/ObsidianGovernor.class", build_governor())
        zf.writestr("com/obsidianclient/core/ObsidianShutdownHook.class", build_shutdown_hook())
        zf.writestr("com/obsidianclient/core/FabricPreLaunch.class", build_fabric_prelaunch())
        zf.writestr("com/obsidianclient/core/FabricEntrypoint.class", build_fabric_client())
        zf.writestr(
            "com/obsidianclient/core/ForgeEntrypoint.class",
            build_forge_entrypoint(
                "com/obsidianclient/core/ForgeEntrypoint",
                "Lnet/minecraftforge/fml/common/Mod;",
                "forge",
            ),
        )
        zf.writestr(
            "com/obsidianclient/core/NeoForgeEntrypoint.class",
            build_forge_entrypoint(
                "com/obsidianclient/core/NeoForgeEntrypoint",
                "Lnet/neoforged/fml/common/Mod;",
                "neoforge",
            ),
        )
    print(f"Built {OUT_JAR} ({OUT_JAR.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
