"use client";

import ReactECharts from "echarts-for-react";
import type { HistoryBar } from "@/lib/api";
import { chartTheme } from "@/lib/chartTheme";

export function KlineChart({ data }: { data: HistoryBar[] }) {
  const dates = data.map((d) => d.date);
  const candles = data.map((d) => [d.open, d.close, d.low, d.high]);
  const volumes = data.map((d) => d.volume);
  const upColors = data.map((d) =>
    (d.close ?? 0) >= (d.open ?? 0) ? chartTheme.rise : chartTheme.fall
  );

  const option = {
    backgroundColor: "transparent",
    animation: true,
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "cross" },
      backgroundColor: chartTheme.tooltipBg,
      borderColor: chartTheme.tooltipBorder,
      textStyle: { color: "#1a2332" },
    },
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    grid: [
      { left: 50, right: 20, top: 30, height: "55%" },
      { left: 50, right: 20, top: "75%", height: "16%" },
    ],
    xAxis: [
      {
        type: "category",
        data: dates,
        boundaryGap: true,
        axisLine: { lineStyle: { color: chartTheme.axisLine } },
        axisLabel: { color: chartTheme.axis, fontSize: 10 },
        min: "dataMin",
        max: "dataMax",
      },
      {
        type: "category",
        gridIndex: 1,
        data: dates,
        axisLabel: { show: false },
        axisLine: { show: false },
        axisTick: { show: false },
      },
    ],
    yAxis: [
      {
        scale: true,
        splitLine: { lineStyle: { color: chartTheme.splitLine } },
        axisLabel: { color: chartTheme.axis, fontSize: 10 },
      },
      {
        scale: true,
        gridIndex: 1,
        splitNumber: 2,
        axisLabel: { show: false },
        splitLine: { show: false },
      },
    ],
    dataZoom: [
      { type: "inside", xAxisIndex: [0, 1], start: 60, end: 100 },
      {
        show: true,
        xAxisIndex: [0, 1],
        type: "slider",
        bottom: 4,
        height: 18,
        borderColor: chartTheme.axisLine,
        textStyle: { color: chartTheme.axis },
        fillerColor: "rgba(15, 118, 110, 0.12)",
        handleStyle: { color: chartTheme.accent },
      },
    ],
    series: [
      {
        name: "K线",
        type: "candlestick",
        data: candles,
        itemStyle: {
          color: chartTheme.rise,
          color0: chartTheme.fall,
          borderColor: chartTheme.rise,
          borderColor0: chartTheme.fall,
        },
      },
      {
        name: "成交量",
        type: "bar",
        xAxisIndex: 1,
        yAxisIndex: 1,
        data: volumes,
        itemStyle: {
          color: (params: { dataIndex: number }) => upColors[params.dataIndex],
        },
      },
    ],
  };

  return (
    <ReactECharts option={option} style={{ height: 380, width: "100%" }} opts={{ renderer: "canvas" }} />
  );
}
