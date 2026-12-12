
define i32 @highest(i32 %b) nounwind {
entry:
 %delta=mul i32 %b,88
 %mon=add i32 %delta,33702020
 %battle=load volatile i32,i32* inttoptr(i32 33702424 to i32*),align 4
 %fieldaddr=add i32 %battle,212
 %fieldp=inttoptr i32 %fieldaddr to i8*
 %field=load volatile i8,i8* %fieldp,align 1
 %room=and i8 %field,56
 %wonder=icmp ne i8 %room,0
 br label %loop
loop:
 %i=phi i32 [0,%entry],[%next,%advance]
 %best=phi i32 [0,%entry],[%newbest,%advance]
 %selected=phi i32 [1,%entry],[%newselected,%advance]
 %early=icmp ult i32 %i,2
 %middle=icmp ult i32 %i,4
 %p1=add i32 %i,1
 %p2=add i32 %i,2
 %p3=select i1 %middle,i32 %p2,i32 3
 %stat=select i1 %early,i32 %p1,i32 %p3
 %def=icmp eq i32 %stat,2
 %spdef=icmp eq i32 %stat,5
 %isdef=or i1 %def,%spdef
 %swap=and i1 %wonder,%isdef
 %swapped=sub i32 7,%stat
 %rawstat=select i1 %swap,i32 %swapped,i32 %stat
 %rawdelta=shl i32 %rawstat,1
 %rawaddr=add i32 %mon,%rawdelta
 %rawp=inttoptr i32 %rawaddr to i16*
 %raw16=load volatile i16,i16* %rawp,align 2
 %raw=zext i16 %raw16 to i32
 %stagebase=add i32 %mon,24
 %stageaddr=add i32 %stagebase,%stat
 %stagep=inttoptr i32 %stageaddr to i8*
 %stage8=load volatile i8,i8* %stagep,align 1
 %stage0=zext i8 %stage8 to i32
 %stageok=icmp ule i32 %stage0,12
 %stage=select i1 %stageok,i32 %stage0,i32 12
 %ratiooffset=shl i32 %stage,1
 %numaddr=add i32 %ratiooffset,165115202
 %denaddr=add i32 %numaddr,1
 %nump=inttoptr i32 %numaddr to i8*
 %denp=inttoptr i32 %denaddr to i8*
 %num8=load volatile i8,i8* %nump,align 1
 %den8=load volatile i8,i8* %denp,align 1
 %num=zext i8 %num8 to i32
 %den=zext i8 %den8 to i32
 %numerator=mul i32 %raw,%num
 %value=call i32 inttoptr(i32 164855895 to i32(i32,i32)*)(i32 %numerator,i32 %den)
 %greater=icmp ugt i32 %value,%best
 %newbest=select i1 %greater,i32 %value,i32 %best
 %newselected=select i1 %greater,i32 %p1,i32 %selected
 br label %advance
advance:
 %next=add i32 %i,1
 %again=icmp ult i32 %next,5
 br i1 %again,label %loop,label %done
done:
 ret i32 %newselected
}
