
define void @clear(i32 %leaving) nounwind {
entry:
 %valid=icmp ult i32 %leaving,4
 br i1 %valid,label %battle,label %done
battle:
 %base=load volatile i32,i32* inttoptr(i32 33702424 to i32*),align 4
 %present=icmp ne i32 %base,0
 br i1 %present,label %state,label %done
state:
 %timeraddr=add i32 %base,302
 %timerp=inttoptr i32 %timeraddr to i16*
 %old16=load volatile i16,i16* %timerp,align 2
 %old=zext i16 %old16 to i32
 %sourceaddr=add i32 %base,304
 %sourcep=inttoptr i32 %sourceaddr to i8*
 %source8=load volatile i8,i8* %sourcep,align 1
 %source=zext i8 %source8 to i32
 br label %loop
loop:
 %i=phi i32 [0,%state],[%next,%advance]
 %timers=phi i32 [%old,%state],[%kept,%advance]
 %shift=shl i32 %i,1
 %shifted=lshr i32 %source,%shift
 %owner=and i32 %shifted,3
 %own=icmp eq i32 %i,%leaving
 %cast=icmp eq i32 %owner,%leaving
 %remove=or i1 %own,%cast
 %offset=add i32 %shift,4
 %mask=shl i32 3,%offset
 %notmask=xor i32 %mask,-1
 %cleared=and i32 %timers,%notmask
 %kept=select i1 %remove,i32 %cleared,i32 %timers
 br label %advance
advance:
 %next=add i32 %i,1
 %inside=icmp ult i32 %next,4
 br i1 %inside,label %loop,label %store
store:
 %new16=trunc i32 %kept to i16
 store volatile i16 %new16,i16* %timerp,align 2
 br label %done
done:
 ret void
}
