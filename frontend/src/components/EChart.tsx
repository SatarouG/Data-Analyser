import React, { forwardRef, useEffect, useImperativeHandle, useRef } from "react";
import * as echarts from "echarts/core";
import { BarChart, LineChart, PieChart, ScatterChart, HeatmapChart, BoxplotChart } from "echarts/charts";
import { GridComponent, TooltipComponent, DataZoomComponent, MarkPointComponent, MarkLineComponent, VisualMapComponent, LegendComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";

echarts.use([BarChart, LineChart, PieChart, ScatterChart, HeatmapChart, BoxplotChart, GridComponent, TooltipComponent, DataZoomComponent,
  MarkPointComponent, MarkLineComponent, VisualMapComponent, LegendComponent, CanvasRenderer]);

export type EChartHandle = { png: () => string | null };

export const TOOLTIP = {
  backgroundColor: "rgba(10,18,36,.96)", borderColor: "#24365c", borderWidth: 1, padding: [8, 10],
  textStyle: { color: "#e6ecf6", fontSize: 12, fontFamily: "Roboto" }, extraCssText: "box-shadow:0 10px 24px rgba(0,0,0,.5);border-radius:8px;",
};
export const AXIS_LABEL = { color: "#c3ccdc", fontSize: 12.5, fontFamily: "Roboto" };
export const SPLIT = { lineStyle: { color: "rgba(120,140,180,.14)" } };

const EChart = forwardRef<EChartHandle, { option: any; style?: React.CSSProperties; className?: string; onClick?: (p: any) => void }>(
  ({ option, style, className, onClick }, ref) => {
    const el = useRef<HTMLDivElement>(null);
    const inst = useRef<echarts.ECharts | null>(null);
    useImperativeHandle(ref, () => ({
      png: () => inst.current?.getDataURL({ type: "png", pixelRatio: 2, backgroundColor: "#0b1428" }) ?? null,
    }));
    useEffect(() => {
      if (!el.current) return;
      inst.current = echarts.init(el.current, undefined, { renderer: "canvas" });
      const ro = new ResizeObserver(() => inst.current?.resize());
      ro.observe(el.current);
      return () => { ro.disconnect(); inst.current?.dispose(); inst.current = null; };
    }, []);
    useEffect(() => {
      inst.current?.setOption({ animationDuration: 600, textStyle: { fontFamily: "Roboto" }, ...option }, true);
    }, [option]);
    useEffect(() => {
      if (!onClick || !inst.current) return;
      inst.current.on("click", onClick);
      return () => { inst.current?.off("click", onClick); };
    }, [onClick]);
    return <div ref={el} className={className} style={{ width: "100%", height: "100%", ...style }} />;
  }
);
export default EChart;

export const grad = (top: string, bottom: string) => new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: top }, { offset: 1, color: bottom }]);
