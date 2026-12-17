"""Check CUDA transfers and the 13B projector GEMM before loading a model."""
import argparse
import json
import os
from pathlib import Path
import traceback


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    report={"status":"running","checks":[],"gpu_uuid":os.environ.get("CUDA_VISIBLE_DEVICES")}
    try:
        import torch
        report.update(torch=torch.__version__,cuda=torch.version.cuda,gpu=torch.cuda.get_device_name(0))
        if torch.cuda.device_count()!=1:
            raise RuntimeError("Expose exactly one CUDA device for the health check")
        def check(name,actual,expected,tolerance):
            torch.cuda.synchronize()
            copied=actual.detach().cpu().float()
            expected=expected.float()
            item=dict(name=name,shape=list(copied.shape),
                      cpu_finite=bool(torch.isfinite(copied).all().item()),
                      gpu_finite=bool(torch.isfinite(actual).all().item()),
                      max_error=float((copied-expected).abs().max().item()))
            item["pass"]=item["cpu_finite"] and item["gpu_finite"] and item["max_error"]<=tolerance
            report["checks"].append(item)
            print("CUDA_HEALTH "+json.dumps(item),flush=True)
            if not item["pass"]:
                raise RuntimeError("GPU numerical health check failed at "+name)
        cpu_x=torch.full((1,576,1024),0.01,dtype=torch.float16)
        cpu_w=torch.full((5120,1024),0.01,dtype=torch.float16)
        gpu_x=cpu_x.cuda()
        gpu_w=cpu_w.cuda()
        check("host_device_roundtrip",gpu_x,cpu_x,0.0)
        check("elementwise_add",gpu_x+gpu_x,cpu_x.float()*2,0.0)
        reference=torch.nn.functional.linear(cpu_x.float(),cpu_w.float())
        check("fp16_projector_gemm",torch.nn.functional.linear(gpu_x,gpu_w),reference,0.001)
        check("fp32_projector_gemm",torch.nn.functional.linear(gpu_x.float(),gpu_w.float()),reference,0.001)
        report["status"]="pass"
        print("CUDA_HEALTH PASS "+report["gpu_uuid"],flush=True)
    except BaseException as error:
        report.update(status="fail",error=repr(error),traceback=traceback.format_exc())
        print("CUDA_HEALTH FAIL "+report["traceback"],flush=True)
    finally:
        args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    if report["status"]!="pass":
        raise SystemExit(1)


if __name__=="__main__":
    main()
