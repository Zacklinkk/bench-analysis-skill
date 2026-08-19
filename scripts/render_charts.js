#!/usr/bin/env node
/**
 * render_charts.js — ECharts SSR PNG 渲染器
 *
 * 从 manifest.json 读取图表列表，加载各 option JSON，
 * 使用 echarts + node-canvas 服务端渲染为 PNG 文件。
 *
 * 依赖安装:
 *   npm install echarts canvas
 *
 * 用法:
 *   node render_charts.js <output_dir> [prefix]
 *
 * 参数:
 *   output_dir  — 包含 manifest.json 和 chart option JSON 的目录
 *   prefix      — 可选的文件名前缀（如 "ModelA_"），默认为空
 *
 * 由 generate_bench_stats.py --format png|both 自动调用，也可手动执行。
 */

const fs = require('fs');
const path = require('path');

async function main() {
    const args = process.argv.slice(2);
    if (args.length < 1) {
        console.error('Usage: node render_charts.js <output_dir> [prefix]');
        process.exit(1);
    }

    const outputDir = args[0];
    const prefix = args[1] || '';

    // 加载 manifest
    const manifestPath = path.join(outputDir, `${prefix}manifest.json`);
    if (!fs.existsSync(manifestPath)) {
        console.error(`[ERROR] Manifest not found: ${manifestPath}`);
        process.exit(1);
    }

    const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf-8'));

    // 延迟加载 echarts 和 canvas，以便检查依赖
    let echarts, createCanvas;
    try {
        echarts = require('echarts');
    } catch (e) {
        console.error('[ERROR] echarts not installed. Run: npm install echarts');
        process.exit(1);
    }
    try {
        const canvasModule = require('canvas');
        createCanvas = canvasModule.createCanvas;
    } catch (e) {
        console.error('[ERROR] canvas (node-canvas) not installed. Run: npm install canvas');
        console.error('  On macOS: brew install pkg-config cairo pango libpng jpeg giflib librsvg pixman');
        console.error('  On Ubuntu: sudo apt-get install build-essential libcairo2-dev libpango1.0-dev libjpeg-dev libgif-dev librsvg2-dev');
        process.exit(1);
    }

    let rendered = 0;
    let failed = 0;

    for (const entry of manifest) {
        const chartFile = path.join(outputDir, entry.file);
        if (!fs.existsSync(chartFile)) {
            console.error(`[WARN] Chart file not found: ${chartFile}, skipping.`);
            failed++;
            continue;
        }

        try {
            const chartData = JSON.parse(fs.readFileSync(chartFile, 'utf-8'));
            const width = chartData.width || 800;
            const height = chartData.height || 400;
            const option = chartData.option;

            // 创建 canvas
            const canvas = createCanvas(width, height);

            // 初始化 echarts（SSR 模式）
            const chart = echarts.init(canvas, null, {
                width: width,
                height: height,
            });

            // 设置白色背景
            option.backgroundColor = option.backgroundColor || '#ffffff';

            // 设置动画关闭（SSR 无需动画）
            option.animation = false;

            chart.setOption(option);

            // 导出 PNG
            const pngPath = path.join(outputDir, entry.png);
            const buffer = canvas.toBuffer('image/png');
            fs.writeFileSync(pngPath, buffer);

            chart.dispose();
            rendered++;
            console.log(`  [OK] ${entry.png} (${width}x${height})`);
        } catch (err) {
            console.error(`  [FAIL] ${entry.id}: ${err.message}`);
            failed++;
        }
    }

    console.log(`\n[DONE] Rendered ${rendered} PNGs, ${failed} failed.`);
    if (failed > 0) {
        process.exit(1);
    }
}

main().catch(err => {
    console.error('[FATAL]', err.message);
    process.exit(1);
});
