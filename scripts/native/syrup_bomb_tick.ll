
define i32 @tick(i32 %target) nounwind {
entry:
 %valid=icmp ult i32 %target,4
 br i1 %valid,label %battle,label %no
battle:
 %base=load volatile i32,i32* inttoptr(i32 33702424 to i32*),align 4
 %present=icmp ne i32 %base,0
 br i1 %present,label %state,label %no
state:
 %twice=shl i32 %target,1
 %shift=add i32 %twice,4
 %step=shl i32 1,%shift
 %mask=shl i32 3,%shift
 %timeraddr=add i32 %base,302
 %timerp=inttoptr i32 %timeraddr to i16*
 %old16=load volatile i16,i16* %timerp,align 2
 %old=zext i16 %old16 to i32
 %used=and i32 %old,%mask
 %active=icmp ne i32 %used,0
 br i1 %active,label %alive,label %no
alive:
 %living=call i32 inttoptr(i32 164999333 to i32(i32)*)(i32 %target)
 %livingok=icmp ne i32 %living,0
 br i1 %livingok,label %apply,label %no
apply:
 %new=sub i32 %old,%step
 %new16=trunc i32 %new to i16
 store volatile i16 %new16,i16* %timerp,align 2
 %sourceaddr=add i32 %base,304
 %sourcep=inttoptr i32 %sourceaddr to i8*
 %source8=load volatile i8,i8* %sourcep,align 1
 %source=zext i8 %source8 to i32
 %sourcebits=lshr i32 %source,%twice
 %owner=and i32 %sourcebits,3
 %owner8=trunc i32 %owner to i8
 %target8=trunc i32 %target to i8
 store volatile i8 %owner8,i8* inttoptr(i32 33702411 to i8*),align 1
 store volatile i8 %target8,i8* inttoptr(i32 33702412 to i8*),align 1
 store volatile i8 %target8,i8* inttoptr(i32 33703051 to i8*),align 1
 store volatile i8 147,i8* inttoptr(i32 33703054 to i8*),align 1
 %mirroraddr=add i32 %base,276
 %mirrorp=inttoptr i32 %mirroraddr to i8*
 %previous8=load volatile i8,i8* %mirrorp,align 1
 %ignore=or i8 %previous8,-128
 store volatile i8 %ignore,i8* %mirrorp,align 1
 %result=call i32 inttoptr(i32 165070397 to i32(i32,i32,i32)*)(i32 %target,i32 2,i32 0)
 %after8=load volatile i8,i8* %mirrorp,align 1
 %afterlow=and i8 %after8,127
 %beforehigh=and i8 %previous8,-128
 %restored=or i8 %afterlow,%beforehigh
 store volatile i8 %restored,i8* %mirrorp,align 1
 %success=icmp eq i32 %result,0
 br i1 %success,label %show,label %no
show:
 call void inttoptr(i32 164933769 to void(i32)*)(i32 164651083)
 ret i32 1
no:
 ret i32 0
}
