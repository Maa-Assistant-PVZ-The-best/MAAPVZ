fun RepositoryHandler.addAliyunMirrors() {
    maven("https://maven.aliyun.com/repository/google") {
        content {
            includeGroupByRegex("com\\.android(\\..*)?")
            includeGroupByRegex("androidx(\\..*)?")
            includeGroupByRegex("com\\.google\\.android(\\..*)?")
            includeGroup("com.google.testing.platform")
        }
    }
    maven("https://maven.aliyun.com/repository/gradle-plugin") {
        content {
            includeGroupByRegex("org\\.gradle(\\..*)?")
        }
    }
    // Central 镜像不限制分组，覆盖 Kotlin、KSP 和 Lint 的传递依赖。
    maven("https://maven.aliyun.com/repository/central")
}

fun RepositoryHandler.addMirrors(skipAliyun: Boolean) {
    if (!skipAliyun) addAliyunMirrors()
    maven("https://repo.huaweicloud.com/repository/maven/")
}

// --init-script 对主构建和 includeBuild("build-logic") 都生效。
// 在读取各自的 settings 前添加镜像，原有仓库仍按原顺序兜底。
gradle.beforeSettings {
    val skipAliyun = providers.environmentVariable("MAAPVZ_SKIP_ALIYUN").orNull == "1"
    pluginManagement.repositories.addMirrors(skipAliyun)
    dependencyResolutionManagement.repositories.addMirrors(skipAliyun)
    if (settingsDir.name == "build-logic") {
        // 显式添加插件仓库后，恢复这个独立构建原本隐式启用的插件门户。
        pluginManagement.repositories.gradlePluginPortal()
    }

    // 标记只有 POM。直接使用其中声明的实现模块，避免探测不存在的标记 JAR。
    pluginManagement.resolutionStrategy.eachPlugin {
        val version = requested.version ?: return@eachPlugin
        val module = when (requested.id.id) {
            "com.google.devtools.ksp" -> "com.google.devtools.ksp:symbol-processing-gradle-plugin"
            "org.jetbrains.kotlin.jvm" -> "org.jetbrains.kotlin:kotlin-gradle-plugin"
            "org.jetbrains.kotlin.plugin.compose" -> "org.jetbrains.kotlin:compose-compiler-gradle-plugin"
            "org.jetbrains.kotlin.plugin.serialization" -> "org.jetbrains.kotlin:kotlin-serialization"
            "com.android.application" -> "com.android.tools.build:gradle"
            "androidx.baselineprofile" -> "androidx.benchmark:benchmark-baseline-profile-gradle-plugin"
            "org.gradle.kotlin.kotlin-dsl" -> "org.gradle.kotlin:gradle-kotlin-dsl-plugins"
            "org.gradle.toolchains.foojay-resolver-convention" -> "org.gradle.toolchains:foojay-resolver"
            else -> return@eachPlugin
        }
        useModule("$module:$version")
    }
}
