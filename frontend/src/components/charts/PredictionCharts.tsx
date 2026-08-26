"use client";

import ReactECharts from "echarts-for-react";
import { chartTheme } from "@/lib/chartTheme";

export function GaugeChart({
  probabilityUp,
  prediction,
}: {
  probabilityUp: number;
  prediction: "up" | "down";
}) {
  const pct = Math.round(probabilityUp * 100);
  const color = prediction === "up" ? chartTheme.rise : chartTheme.fall;
  const option = {
    backgroundColor: "transparent",
    series: [
      {
        type: "gauge",
        startAngle: 210,
        endAngle: -30,
        min: 0,
        max: 100,
        progress: {
          show: true,
          width: 16,
          itemStyle: { color },
        },
        axisLine: {
          lineStyle: { width: 16, color: [[1, chartTheme.splitLine]] },
        },
        axisTick: { show: false },
        splitLine: { show: false },
        axisLabel: { show: false },
        pointer: { show: false },
        title: { show: true, offsetCenter: [0, "70%"], color: chartTheme.axis, fontSize: 14 },
        detail: {
          valueAnimation: true,
          fontSize: 42,
          fontWeight: 700,
          color,
          offsetCenter: [0, "10%"],
          formatter: "{value}%",
        },
        data: [{ value: pct, name: prediction === "up" ? "看涨概率" : "看跌为主" }],
      },
    ],
  };
  return <ReactECharts option={option} style={{ height: 260 }} />;
}

export function RadarChart({
  breakdown,
}: {
  breakdown: Record<string, { score: number; weight?: number; detail?: string }>;
}) {
  const labels: Record<string, string> = {
    news: "消息面",
    momentum: "动量",
    volume: "量能",
    flow: "资金",
    event: "事件",
    sentiment: "情绪",
    market: "大盘",
    agent: "Agent",
  };
  const keys = Object.keys(labels).filter((k) => breakdown[k]);
  const option = {
    backgroundColor: "transparent",
    radar: {
      indicator: keys.map((k) => ({ name: labels[k], max: 1, min: -1 })),
      splitArea: { areaStyle: { color: ["#f8fafb", "#ffffff"] } },
      axisName: { color: chartTheme.axis, fontSize: 11 },
      splitLine: { lineStyle: { color: chartTheme.axisLine } },
    },
    series: [
      {
        type: "radar",
        data: [
          {
            value: keys.map((k) => breakdown[k]?.score ?? 0),
            name: "得分",
            areaStyle: { color: chartTheme.accentSoft },
            lineStyle: { color: chartTheme.accent },
            itemStyle: { color: chartTheme.accent },
          },
        ],
      },
    ],
  };
  return <ReactECharts option={option} style={{ height: 280 }} />;
}

export function WaterfallChart({
  breakdown,
}: {
  breakdown: Record<string, { score: number; weight?: number; detail?: string }>;
}) {
  const labels: Record<string, string> = {
    news: "消息面",
    momentum: "动量",
    volume: "量能",
    flow: "资金",
    event: "事件",
    sentiment: "情绪",
    market: "大盘",
    agent: "Agent",
  };
  const keys = Object.keys(labels).filter((k) => breakdown[k]);
  const contrib = keys.map((k) => {
    const b = breakdown[k];
    return (b.score ?? 0) * (b.weight ?? 0);
  });
  const option = {
    backgroundColor: "transparent",
    grid: { left: 60, right: 20, top: 30, bottom: 40 },
    xAxis: {
      type: "category",
      data: keys.map((k) => labels[k]),
      axisLabel: { color: chartTheme.axis, fontSize: 11 },
      axisLine: { lineStyle: { color: chartTheme.axisLine } },
    },
    yAxis: {
      type: "value",
      splitLine: { lineStyle: { color: chartTheme.splitLine } },
      axisLabel: { color: chartTheme.axis },
    },
    tooltip: {
      trigger: "axis",
      backgroundColor: chartTheme.tooltipBg,
      borderColor: chartTheme.tooltipBorder,
      textStyle: { color: "#1a2332" },
    },
    series: [
      {
        type: "bar",
        data: contrib.map((v) => ({
          value: Number(v.toFixed(4)),
          itemStyle: {
            color: v >= 0 ? chartTheme.rise : chartTheme.fall,
            borderRadius: [6, 6, 0, 0],
          },
        })),
        barWidth: 28,
      },
    ],
  };
  return <ReactECharts option={option} style={{ height: 260 }} />;
}
