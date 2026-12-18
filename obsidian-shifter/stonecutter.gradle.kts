plugins {
    id("dev.kikugie.stonecutter")
}

stonecutter active "1.21.4-fabric"

stonecutter registerChiseled tasks.register("chiseledBuild", stonecutter.chiseled) {
    group = "obsidian"
    ofTask("build")
}

stonecutter registerChiseled tasks.register("chiseledClean", stonecutter.chiseled) {
    group = "obsidian"
    ofTask("clean")
}
