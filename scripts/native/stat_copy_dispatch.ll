
define i32 @process(i32 %action,i32 %a,i32 %b,i32 %c) nounwind {
entry:
 %base=load volatile i32,i32* inttoptr(i32 33702424 to i32*),align 4
 %present=icmp ne i32 %base,0
 br i1 %present,label %choose,label %no
choose:
 %ma=add i32 %base,305
 %mp=inttoptr i32 %ma to i8*
 %mode8=load volatile i8,i8* %mp,align 1
 %mode=zext i8 %mode8 to i32
 switch i32 %action,label %no [i32 1,label %drain i32 2,label %restore i32 3,label %clear]
clear:
 %validclear=icmp ult i32 %a,4
 br i1 %validclear,label %clear_do,label %no
clear_do:
 %clearoff=shl i32 %a,2
 %clearstart=add i32 %base,308
 %clearaddr=add i32 %clearstart,%clearoff
 %clearp=inttoptr i32 %clearaddr to i32*
 store volatile i32 0,i32* %clearp,align 4
 br label %no
restore:
 %busy=and i32 %mode,128
 %hascontext=icmp ne i32 %busy,0
 br i1 %hascontext,label %restore_do,label %no
restore_do:
 %s0=add i32 %base,324
 %s1=add i32 %s0,1
 %s2=add i32 %s0,2
 %s3=add i32 %s0,3
 %s0p=inttoptr i32 %s0 to i8*
 %s1p=inttoptr i32 %s1 to i8*
 %s2p=inttoptr i32 %s2 to i8*
 %s3p=inttoptr i32 %s3 to i8*
 %v0=load volatile i8,i8* %s0p,align 1
 %v1=load volatile i8,i8* %s1p,align 1
 %v2=load volatile i8,i8* %s2p,align 1
 %v3=load volatile i8,i8* %s3p,align 1
 store volatile i8 %v0,i8* inttoptr(i32 33702411 to i8*),align 1
 store volatile i8 %v1,i8* inttoptr(i32 33702412 to i8*),align 1
 store volatile i8 %v2,i8* inttoptr(i32 33703051 to i8*),align 1
 store volatile i8 %v3,i8* inttoptr(i32 33703054 to i8*),align 1
 store volatile i8 0,i8* %mp,align 1
 br label %no
drain:
 %idle=icmp eq i32 %mode,0
 br i1 %idle,label %drain_start,label %no
drain_start:
 %dc8=load volatile i8,i8* inttoptr(i32 33701996 to i8*),align 1
 %dc=zext i8 %dc8 to i32
 br label %outer
outer:
 %kind=phi i32 [1,%drain_start],[2,%next_kind]
 %bit=shl i32 %kind,28
 br label %drain_loop
drain_loop:
 %j=phi i32 [0,%outer],[%jnext,%drain_next]
 %dm=icmp ult i32 %j,%dc
 br i1 %dm,label %drain_battler,label %kind_end
drain_battler:
 %orderaddr=add i32 %j,33702014
 %orderp=inttoptr i32 %orderaddr to i8*
 %who8=load volatile i8,i8* %orderp,align 1
 %who=zext i8 %who8 to i32
 %whovalid=icmp ult i32 %who,4
 br i1 %whovalid,label %drain_word,label %drain_next
drain_word:
 %qoff=shl i32 %who,2
 %qstart=add i32 %base,308
 %qaddr=add i32 %qstart,%qoff
 %qp=inttoptr i32 %qaddr to i32*
 %q=load volatile i32,i32* %qp,align 4
 %pending=and i32 %q,%bit
 %has=icmp ne i32 %pending,0
 br i1 %has,label %drain_remove,label %drain_next
drain_remove:
 %notbit=xor i32 %bit,-1
 %remaining=and i32 %q,%notbit
 %leftflags=and i32 %remaining,805306368
 %hasmore=icmp ne i32 %leftflags,0
 %rest=select i1 %hasmore,i32 %remaining,i32 0
 store volatile i32 %rest,i32* %qp,align 4
 %da=call i32 inttoptr(i32 164999333 to i32(i32)*)(i32 %who)
 %dalive=icmp ne i32 %da,0
 br i1 %dalive,label %drain_validate,label %drain_next
drain_validate:
 %iskindability=icmp eq i32 %kind,1
 br i1 %iskindability,label %drain_valid_ability,label %drain_valid_item
drain_valid_ability:
 %va=call i32 inttoptr(i32 164927417 to i32(i32,i32)*)(i32 %who,i32 365)
 %vab=icmp ne i32 %va,0
 br i1 %vab,label %save_context,label %drain_next
drain_valid_item:
 %wbmoff=mul i32 %who,88
 %wiaddr=add i32 %wbmoff,33702066
 %wip=inttoptr i32 %wiaddr to i16*
 %wi=load volatile i16,i16* %wip,align 2
 %iswi=icmp eq i16 %wi,836
 br i1 %iswi,label %drain_valid_effect,label %drain_next
drain_valid_effect:
 %ve=call i32 inttoptr(i32 165054117 to i32(i32,i32)*)(i32 %who,i32 1)
 %veb=icmp eq i32 %ve,253
 br i1 %veb,label %save_context,label %drain_next
save_context:
 %msg=select i1 %iskindability,i32 %a,i32 %b
 %applyfp=inttoptr i32 %c to i32(i32,i32,i32,i32)*
 %applied=call i32 %applyfp(i32 %kind,i32 %who,i32 %q,i32 %msg)
 %changed=icmp ne i32 %applied,0
 br i1 %changed,label %dispatch_done,label %drain_next
dispatch_done:
 ret i32 1
drain_next:
 %jnext=add i32 %j,1
 br label %drain_loop
kind_end:
 %first=icmp eq i32 %kind,1
 br i1 %first,label %next_kind,label %no
next_kind:
 br label %outer
no:
 ret i32 0
}
