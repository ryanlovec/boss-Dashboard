"""本地模拟曲线及可见提示框，不访问外部服务。"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from playwright.async_api import Error, async_playwright

from boss_dashboard.portal_chart import _series, chart_rows

START = datetime(2026, 5, 1, 23, 59, tzinfo=timezone(timedelta(hours=8))).timestamp()
END = START + 180
TIPS = {"23:59\n消耗（元）：1.25\n支付金额\n0\n成交金额: 20",
        "00:00\n消耗: 3\n支付金额: 6\n综合ROI: 11",
        "00:01\n消耗: 0\n支付金额: 0"}


def test_complete_series_uses_platform_payment_columns_only():
    assert _series(TIPS, "qianchuan", START, END, START) == [
        dict(time=START, spend=1.25, ad_gmv=0),
        dict(time=START + 60, spend=3, ad_gmv=6),
        dict(time=START + 120, spend=0, ad_gmv=0)]


@pytest.mark.parametrize("tips", [
    set(), {"23:59\n支付金额: 1"}, {t for t in TIPS if not t.startswith("00:00")},
    {t for t in TIPS if not t.startswith("23:59")}, {t for t in TIPS if not t.startswith("00:01")},
    {t.replace("支付金额: 6", "支付金额: --") for t in TIPS},
    {t.replace("消耗", "累计消耗") for t in TIPS}, {t + "\n近5分钟" for t in TIPS},
    {t + "\n5分钟趋势" for t in TIPS},
    {t + "\n09:11" for t in TIPS}, TIPS | {"00:00\n消耗: 88\n支付金额: 6"},
])
def test_no_partial_conflicting_or_cumulative_results(tips):
    assert _series(tips, "qianchuan", START, END, START) == []


async def _local_chart():
    async with async_playwright() as engine:
        try:
            browser = await engine.chromium.launch(headless=True, channel="chromium")
        except Error as exc:
            if "Executable doesn't exist" in str(exc):
                pytest.skip("未安装 Chromium")
            raise
        try:
            page = await browser.new_page()
            await page.route("**/*", lambda route: route.abort())
            await page.set_content("""
                <figure>
                    <figcaption>直播间分钟趋势</figcaption>
                    <canvas width="420" height="170"></canvas>
                    <div role="tooltip" style="display:none;white-space:pre"></div>
                </figure>
                <script>
                    const chart = document.querySelector('canvas');
                    const tip = document.querySelector('[role=tooltip]');
                    const line = chart.getContext('2d');
                    line.moveTo(0,110); line.lineTo(210,90); line.lineTo(420,100); line.stroke();
                    chart.addEventListener('mousemove', e => {
                        const i = Math.floor(e.offsetX / 140);
                        const t = ['23:59','00:00','00:01'][i];
                        tip.style.display = 'block';
                        tip.innerText = t + '\\n在线人数：' + [20,35,31][i] + '人' +
                            '\\n进入 ' + [4,15,0][i] + '\\n离开 ' + [0,0,4][i] + '\\n投流消耗 100';
                    });
                </script>
            """)
            rows = await chart_rows(page, "douyin", START, END, START)
            assert rows == [
                dict(time=START, online=20, entered=4, left=0),
                dict(time=START + 60, online=35, entered=15, left=0),
                dict(time=START + 120, online=31, entered=0, left=4)]
            await page.locator("figcaption").evaluate("el => el.innerText = '累计数据趋势'")
            assert await chart_rows(page, "douyin", START, END, START) == []
        finally:
            await browser.close()


def test_chromium_hover_on_synthetic_page():
    asyncio.run(_local_chart())
