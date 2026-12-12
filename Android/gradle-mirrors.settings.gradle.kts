// 主构建和 build-logic 都在 pluginManagement 阶段加载，早于 settings 插件解析。
fun RepositoryHandler.addMirrors() {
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
    // Central 镜像不限制分组，也可解析 Kotlin、KSP 的插件标记和 Lint 的传递依赖。
    maven("https://maven.aliyun.com/repository/central")
    maven("https://repo.huaweicloud.com/repository/maven/")
}

pluginManagement.repositories.addMirrors()
dependencyResolutionManagement.repositories.addMirrors()
