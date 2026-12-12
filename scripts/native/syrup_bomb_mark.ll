
define void @mark(i32 %target,i32 %owner) nounwind {
entry:
 %a=icmp ult i32 %target,4
 %b=icmp ult i32 %owner,4
 %ok=and i1 %a,%b
 br i1 %ok,label %battle,label %done
battle:
 %base=load volatile i32,i32* inttoptr(i32 33702424 to i32*),align 4
 %present=icmp ne i32 %base,0
 br i1 %present,label %state,label %done
state:
 %twice=shl i32 %target,1
 %shift=add i32 %twice,4
 %mask=shl i32 3,%shift
 %timeraddr=add i32 %base,302
 %timerp=inttoptr i32 %timeraddr to i16*
 %old16=load volatile i16,i16* %timerp,align 2
 %old=zext i16 %old16 to i32
 %used=and i32 %old,%mask
 %fresh=icmp eq i32 %used,0
 br i1 %fresh,label %apply,label %done
apply:
 %new=or i32 %old,%mask
 %new16=trunc i32 %new to i16
 store volatile i16 %new16,i16* %timerp,align 2
 %sourceaddr=add i32 %base,304
 %sourcep=inttoptr i32 %sourceaddr to i8*
 %sources8=load volatile i8,i8* %sourcep,align 1
 %sources=zext i8 %sources8 to i32
 %ownermask=shl i32 3,%twice
 %notmask=xor i32 %ownermask,-1
 %kept=and i32 %sources,%notmask
 %shifted=shl i32 %owner,%twice
 %newsource=or i32 %kept,%shifted
 %source8=trunc i32 %newsource to i8
 store volatile i8 %source8,i8* %sourcep,align 1
 br label %done
done:
 ret void
}
