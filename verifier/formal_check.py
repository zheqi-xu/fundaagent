"""CPU checkpoint verification and batched scores, extracted from the original training audit."""
import numpy as np
from common import model_ok, sha
from formal_data import require

def cpu_model(folder,hashes):
    import torch
    from transformers import DebertaV2ForSequenceClassification
    model_ok(False)
    for name in ['config.json','model.safetensors']:require(sha(folder/name)==hashes[name],'file digest mismatch')
    net,details=DebertaV2ForSequenceClassification.from_pretrained(str(folder),local_files_only=True,use_safetensors=True,output_loading_info=True)
    require(not any(details.get(x) for x in ['mismatched_keys','unexpected_keys','missing_keys','error_msgs']),'invalid model')
    net.float().cpu().eval()
    require(net.config.id2label[1]=='Supported' and next(net.parameters()).device.type=='cpu','class mapping or device')
    return net

def cpu_scores(model,tokens,batch=4):
    import torch
    values=[]
    with torch.inference_mode():
        for offset in range(0,len(tokens),batch):
            x=torch.as_tensor(tokens[offset:offset+batch],dtype=torch.long,device='cpu')
            logits=model(input_ids=x,attention_mask=x.ne(0).long()).logits
            values.append(logits.float().softmax(-1)[:,1].cpu().numpy().astype(np.float64))
    return np.concatenate(values)
