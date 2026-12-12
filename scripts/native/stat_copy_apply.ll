define i32 @apply(i32 %kind,i32 %who,i32 %q,i32 %msg) nounwind {
entry:
 %base=load volatile i32,i32* inttoptr(i32 33702424 to i32*),align 4
 %ma=add i32 %base,305
 %mp=inttoptr i32 %ma to i8*
 %who8=trunc i32 %who to i8
 %iskindability=icmp eq i32 %kind,1
 br label %save_context
save_context:
 %save0=add i32 %base,324
 %save1=add i32 %save0,1
 %save2=add i32 %save0,2
 %save3=add i32 %save0,3
 %save0p=inttoptr i32 %save0 to i8*
 %save1p=inttoptr i32 %save1 to i8*
 %save2p=inttoptr i32 %save2 to i8*
 %save3p=inttoptr i32 %save3 to i8*
 %old0=load volatile i8,i8* inttoptr(i32 33702411 to i8*),align 1
 %old1=load volatile i8,i8* inttoptr(i32 33702412 to i8*),align 1
 %old2=load volatile i8,i8* inttoptr(i32 33703051 to i8*),align 1
 %old3=load volatile i8,i8* inttoptr(i32 33703054 to i8*),align 1
 store volatile i8 %old0,i8* %save0p,align 1
 store volatile i8 %old1,i8* %save1p,align 1
 store volatile i8 %old2,i8* %save2p,align 1
 store volatile i8 %old3,i8* %save3p,align 1
 %busykind=or i32 %kind,128
 %busykind8=trunc i32 %busykind to i8
 store volatile i8 %busykind8,i8* %mp,align 1
 store volatile i8 %who8,i8* inttoptr(i32 33702411 to i8*),align 1
 store volatile i8 %who8,i8* inttoptr(i32 33702412 to i8*),align 1
 store volatile i8 %who8,i8* inttoptr(i32 33703051 to i8*),align 1
 br label %apply_loop
apply_loop:
 %st=phi i32 [1,%save_context],[%stnext,%apply_next]
 %changed=phi i1 [false,%save_context],[%changednext,%apply_next]
 %stm=icmp ule i32 %st,7
 br i1 %stm,label %apply_amount,label %apply_done
apply_amount:
 %sm=add i32 %st,-1
 %ss=shl i32 %sm,2
 %ar=lshr i32 %q,%ss
 %amount=and i32 %ar,15
 %nonzero=icmp ne i32 %amount,0
 br i1 %nonzero,label %apply_native,label %apply_next_empty
apply_native:
 %stageoff=mul i32 %who,88
 %stagebase=add i32 %stageoff,33702044
 %stageaddr=add i32 %stagebase,%st
 %stagep=inttoptr i32 %stageaddr to i8*
 br label %apply_chunk
apply_chunk:
 %remainingamount=phi i32 [%amount,%apply_native],[%remainder,%apply_more]
 %chunkchanged=phi i1 [%changed,%apply_native],[%cchanged,%apply_more]
 %beforestage=load volatile i8,i8* %stagep,align 1
 %bound=icmp ugt i32 %remainingamount,3
 %n=select i1 %bound,i32 3,i32 %remainingamount
 %amtflag=shl i32 %n,4
 %changer=or i32 %amtflag,%st
 %changer8=trunc i32 %changer to i8
 store volatile i8 %changer8,i8* inttoptr(i32 33703054 to i8*),align 1
 %success=call i32 inttoptr(i32 165070397 to i32(i32,i32,i32)*)(i32 %who,i32 2,i32 0)
 %afterstage=load volatile i8,i8* %stagep,align 1
 %didchange=icmp ne i8 %beforestage,%afterstage
 %cchanged=or i1 %chunkchanged,%didchange
 %remainder=sub i32 %remainingamount,%n
 %hasremaining=icmp ne i32 %remainder,0
 br i1 %hasremaining,label %apply_more,label %apply_next
apply_more:
 br label %apply_chunk
apply_next_empty:
 br label %apply_next
apply_next:
 %changednext=phi i1 [%changed,%apply_next_empty],[%cchanged,%apply_chunk]
 %stnext=add i32 %st,1
 br label %apply_loop
apply_done:
 br i1 %changed,label %message,label %failed_restore
failed_restore:
 store volatile i8 %old0,i8* inttoptr(i32 33702411 to i8*),align 1
 store volatile i8 %old1,i8* inttoptr(i32 33702412 to i8*),align 1
 store volatile i8 %old2,i8* inttoptr(i32 33703051 to i8*),align 1
 store volatile i8 %old3,i8* inttoptr(i32 33703054 to i8*),align 1
 store volatile i8 0,i8* %mp,align 1
 ret i32 0
message:
 br i1 %iskindability,label %ability_message,label %item_message
ability_message:
 store volatile i16 365,i16* inttoptr(i32 33812488 to i16*),align 2
 br label %enqueue
item_message:
 store volatile i16 836,i16* inttoptr(i32 33702408 to i16*),align 2
 br label %enqueue
enqueue:
 call void inttoptr(i32 164933693 to void(i32)*)(i32 %msg)
 ret i32 1
}
