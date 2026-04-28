<?php

use Illuminate\Support\Facades\Route;
use Modules\ReportCompareApi\Http\Controllers\ReportCompareApiController;

Route::middleware(['auth', 'verified'])->group(function () {
    Route::resource('reportcompareapis', ReportCompareApiController::class)->names('reportcompareapi');
});
