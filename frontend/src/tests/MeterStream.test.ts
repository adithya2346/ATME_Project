import {afterEach,expect,it,vi} from "vitest";
import {startMeterStream} from "../lib/meterStream";
import {historyWindow,summarize} from "../lib/meterHistory";
import type {VirtualMeterReadingPayload} from "../types/virtualMeter";

afterEach(()=>{vi.useRealTimers();vi.unstubAllGlobals()});

it("requires a matching ACK and retries after a silent connection",()=>{
 vi.useFakeTimers();
 const sockets:Socket[]=[];
 class Socket{
   static OPEN=1;
   readyState=1;
   send=vi.fn();
   close=vi.fn();
   onopen=()=>{};
   onmessage=(_event:{data:string})=>{void _event};
   constructor(){sockets.push(this)}
 }
 vi.stubGlobal("WebSocket",Socket);
 const reading={timestamp:"2026-01-01T00:00:00Z",voltage:230,current:1,total_power_w:230,overload:false} as VirtualMeterReadingPayload;
 const log=vi.fn();
 const stop=startMeterStream("",2,()=>reading,vi.fn(),log);
 const socket=sockets[0];
 socket.onopen();
 vi.advanceTimersByTime(2000);
 expect(socket.send).toHaveBeenCalledOnce();
 socket.onmessage({data:'{"type":"ack","timestamp":"wrong"}'});
 expect(log).not.toHaveBeenCalled();
 socket.onmessage({data:JSON.stringify({type:"ack",timestamp:reading.timestamp})});
 expect(log).toHaveBeenCalledWith(expect.objectContaining({status:"ok",transport:"ws"}));
 vi.advanceTimersByTime(23000);
 expect(socket.close).toHaveBeenCalledOnce();
 expect(sockets).toHaveLength(2);
 stop();
 vi.advanceTimersByTime(60000);
 expect(sockets).toHaveLength(2);
 expect(sockets[1].close).toHaveBeenCalledOnce();
});

it("computes energy only from sampled seconds and excludes expired minutes",()=>{
 const history=summarize(summarize(summarize([],0,900),1000,2700),3600000,120);
 expect(historyWindow(history,1,3600000)).toHaveLength(1);
 expect(historyWindow(history,24,3600000)[0]).toMatchObject({watts:1800,kwh:0.001,peak:2700});
});
