// Unit-level check for issue 25889: UnpackPolyLine() must keep a repeated closing point.
#include <api/api_utils.h>
#include <api/common/types/base_types.pb.h>
#include <geometry/shape_line_chain.h>
#include <cstdio>

using namespace kiapi::common;

static void addPt( types::PolyLine& aPl, int x, int y )
{
    types::PolyLineNode* n = aPl.mutable_nodes()->Add();
    n->mutable_point()->set_x_nm( x );
    n->mutable_point()->set_y_nm( y );
}

int main()
{
    // Closed triangle that repeats its first point at the end (as SOT-223-3_TabPin2 does)
    types::PolyLine pl;
    addPt( pl, 0, 0 );
    addPt( pl, 1000000, 0 );
    addPt( pl, 0, 1000000 );
    addPt( pl, 0, 0 );
    pl.set_closed( true );

    SHAPE_LINE_CHAIN slc = UnpackPolyLine( pl );

    // Round trip as UpdateItems does
    types::PolyLine back;
    PackPolyLine( back, slc );

    // A closed chain whose last arc ends on the first point must still share it
    types::PolyLine arcPl;
    addPt( arcPl, 0, 0 );
    addPt( arcPl, 2000000, 0 );
    types::PolyLineNode* a = arcPl.mutable_nodes()->Add();
    a->mutable_arc()->mutable_start()->set_x_nm( 2000000 );
    a->mutable_arc()->mutable_start()->set_y_nm( 0 );
    a->mutable_arc()->mutable_mid()->set_x_nm( 1000000 );
    a->mutable_arc()->mutable_mid()->set_y_nm( 1000000 );
    a->mutable_arc()->mutable_end()->set_x_nm( 0 );
    a->mutable_arc()->mutable_end()->set_y_nm( 0 );
    arcPl.set_closed( true );
    SHAPE_LINE_CHAIN arcSlc = UnpackPolyLine( arcPl );

    printf( "points sent 4, unpacked %d, packed back %d; arc chain: points %d, first point shared %d\n",
            slc.PointCount(), back.nodes_size(), arcSlc.PointCount(),
            (int) arcSlc.IsSharedPt( 0 ) );

    if( arcSlc.CPoint( 0 ) == arcSlc.CLastPoint() )
        printf( "WARNING: the closing arc does not share the first point\n" );

    if( slc.PointCount() == 4 && back.nodes_size() == 4 )
        printf( "NOT_REPRODUCED\n" );
    else
        printf( "REPRODUCED: the repeated closing point was dropped\n" );

    return 0;
}
