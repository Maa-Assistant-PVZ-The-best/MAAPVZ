// 主构建和 build-logic 都在 pluginManagement 阶段加载，早于 settings 插件解析。
// 这些插件的标记只有 POM。按其声明直接解析实现模块，避免为不存在的标记 JAR
// 发送 HEAD 请求，镜像把 404 误报成 5xx 时会导致 Gradle 禁用整个仓库。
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

fun RepositoryHandler.addMirrors() {
    if (providers.environmentVariable("MAAPVZ_SKIP_ALIYUN").orNull != "1") {
        addAliyunMirrors()
    }
    maven("https://repo.huaweicloud.com/repository/maven/")
}

pluginManagement.repositories.addMirrors()
dependencyResolutionManagement.repositories.addMirrors()
