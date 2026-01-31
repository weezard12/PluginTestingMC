# Minecraft Plugin Tester (UI)

A desktop UI to test a plugin jar against multiple Minecraft server versions in parallel.

## Features
- Configurable plugin jar path and servers root
- Parallel server testing with per-version status
- Full server logs per version (view in UI and on disk)
- Optional auto-terminate existing servers and auto-accept EULA
- Supports multiple JDKs based on server version

## Quick start
1. Create a servers root folder with one subfolder per version (example: `1.20.4`, `1.21.1`).
2. Each server folder should contain the server jar (default `paper.jar`).
3. Run the app:

```bash
python app.py
```

## Configuration
The app stores settings in `config.json` in the project root. You can also set per-JDK paths using the Java Homes section.
If you do not set Java Homes, the app will look for `JAVA8_HOME`, `JAVA16_HOME`, `JAVA17_HOME`, and `JAVA21_HOME`,
or `jdks/jdk<version>` under the project root.
Theme defaults to dark mode. Set `"theme": "light"` in `config.json` to switch.
Set `"maxParallel": "all"` to run every server at once.
Enable `"clearPlugins": true` to fully clear each server's `plugins` folder before tests.
Enable `"copyPluginJar": true` to copy and replace the plugin jar in each server.

## Logs
Session logs are written under the configured logs root (default `logs/<timestamp>/version/server.log`).
